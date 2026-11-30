"""A GO1 host without the phone's firmware: runs a GO1N program in Unicorn on the
ARMv4T model (TI925T, like the B220's core) with the GO1 API (sdk/go1.h) in Python.

What it models of the SD Apps loader of https://github.com/mathyber/explay-b220:
loading and relocation, the API table and its calls, GO1_CLOSE on exit, on a
long right soft key and on the red key unless the program answers GO1_KEEP, one
window timer, the App Heap (first fit, with heap_free as the largest block) and the
Static Byte Heap, files of an in-memory card (E:\\...), the 176x220 RGB565 frame
buffer. Not modelled: the network (always off) and the loader's own list.

    host = Go1Host(program, files={'E:\\\\JAVALIB.JAR': ...})
    host.open()                       # GO1_OPEN
    host.run_timer(200, until=lambda: '[finished]' in host.texts)
    host.key(GO1_OK)                  # press and release

ARMv4T matters: on it a load into pc does not switch to Thumb and BLX, CLZ and
CP15 do not exist; the phone reset on such code while an ARM926 model ran it.
As a tool: python -m tools.go1host JAVA.GO1 --file E:\\APP.JAR=app.jar --ticks 300 --shot s.png
"""
import argparse
import fnmatch
import struct
from pathlib import Path

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_MODE_BIG_ENDIAN, UC_HOOK_CODE, UcError
from unicorn.arm_const import (UC_ARM_REG_CPSR, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0,
                               UC_ARM_REG_SP, UC_CPU_ARM_TI925T)

GO1_OPEN, GO1_TIMER, GO1_CLOSE, GO1_PAINT, GO1_KEEP = 0xf021, 0xf020, 0xf022, 0xf024, 2
GO1_PRESS, GO1_RELEASE, GO1_LONG, GO1_LONG_RELEASE, GO1_REPEAT = 0xfa00, 0xfb00, 0xfc00, 0xfd00, 0xfe00
GO1_UP, GO1_DOWN, GO1_LEFT, GO1_RIGHT = 1, 2, 3, 4
GO1_STAR, GO1_0, GO1_HASH = 0x11, 0x12, 0x13
GO1_SOFT_LEFT, GO1_SOFT_RIGHT, GO1_END, GO1_OK = 0x16, 0x17, 0x18, 0x1b
GO1_DIGITS = {str(d): (0x08+d-1 if d else GO1_0) for d in range(10)}
GO1_AGAIN, GO1_ERROR = 0xfffffffe, 0xffffffff
WIDTH, HEIGHT = 176, 220

# Address space (all big-endian RAM).
PROGRAM = 0x04000000          # the GO1N image and .bss
API = 0x05000000              # the Go1Api table, then one ARM "bx lr" per function
STACK_TOP = 0x05100000
SCREEN = 0x05200000
RETURN = 0x05300000           # lr of an entry call: execution stops here
APP_HEAP, APP_HEAP_SIZE = 0x06000000, 0x180000
STATIC_HEAP, STATIC_HEAP_SIZE = 0x07000000, 220*1024
STATIC_KEEP = 64*1024         # the loader leaves this much of the Static Byte Heap to the firmware
POOL_MARGIN = 128
FUNCTIONS = ('alloc', 'free', 'open', 'file_size', 'read', 'close', 'fill', 'text', 'exit', 'heap_free',
             'screen', 'flush', 'timer', 'ms', 'seek', 'open_wide', 'text_wide', 'find_first', 'find_next',
             'find_close', 'text_at', 'net_start', 'net_state', 'dns', 'tcp_open', 'tcp_connect', 'tcp_send',
             'tcp_recv', 'tcp_close', 'clock', 'create', 'open_update', 'open_append', 'write', 'remove',
             'make_dir', 'rename', 'alloc_static')
BX_LR = 0xe12fff1e


class Go1Error(Exception):
    pass


class Heap:
    """First-fit blocks in [start, start+size), 8-byte aligned."""
    def __init__(self, start, size):
        self.start, self.size, self.blocks = start, size, {}

    def gaps(self):
        at = self.start
        for address in sorted(self.blocks):
            yield at, address-at
            at = address+self.blocks[address]
        yield at, self.start+self.size-at

    def largest(self):
        return max(size for _, size in self.gaps())

    def alloc(self, size):
        size = (size+7) & ~7
        for at, gap in self.gaps():
            if gap >= size:
                self.blocks[at] = size
                return at
        return 0

    def free(self, address):
        return self.blocks.pop(address, None) is not None


class Go1Host:
    def __init__(self, program, files=None, app_heap=APP_HEAP_SIZE, static_heap=STATIC_HEAP_SIZE,
                 budget=4_000_000_000, clock=0, tick_ms=20):
        self.files = dict(files or {})
        self.tick_ms = tick_ms
        self.budget = budget
        self.uc = uc = Uc(UC_ARCH_ARM, UC_MODE_ARM | UC_MODE_BIG_ENDIAN)
        uc.ctl_set_cpu_model(UC_CPU_ARM_TI925T)
        for base, size in ((PROGRAM, 0x200000), (API, 0x101000), (SCREEN, 0x100000), (RETURN, 0x1000),
                           (APP_HEAP, 0x400000), (STATIC_HEAP, 0x100000)):
            uc.mem_map(base, size)
        self.app_heap, self.static_heap = Heap(APP_HEAP, app_heap), Heap(STATIC_HEAP, static_heap)
        self.texts, self.flushes, self.timers, self.writes, self.allocated, self.freed = [], [], [], [], [], []
        self.handles, self.searches, self.next_handle = {}, {}, 1
        self.opens, self.closed = [], 0
        self.timer_ms = self.timer_periodic = 0
        self.now, self.clock_seconds = 0, clock
        self.exited = self.closed_program = False
        self.title, self.icon = None, None
        self._load(program)
        table = struct.pack('>II', 1, 8+4*len(FUNCTIONS))
        table += b''.join(struct.pack('>I', self._stub(i)) for i in range(len(FUNCTIONS)))
        uc.mem_write(API, table)
        uc.mem_write(self._stub(0), struct.pack('>I', BX_LR)*len(FUNCTIONS))
        uc.mem_write(RETURN, struct.pack('>I', BX_LR))
        uc.hook_add(UC_HOOK_CODE, self._call, begin=self._stub(0), end=self._stub(len(FUNCTIONS)-1))

    @staticmethod
    def _stub(index):
        return API+0x1000+4*index

    def _load(self, data):
        if data[:4] != b'GO1N' or struct.unpack_from('>HH', data, 4) != (1, 32):
            raise Go1Error('Not a GO1N program')
        length, bss, entry, count, icon, title = struct.unpack_from('>6I', data, 8)
        image = bytearray(data[32:32+length])
        for k in range(count):
            offset = struct.unpack_from('>I', data, 32+length+4*k)[0]
            struct.pack_into('>I', image, offset, (struct.unpack_from('>I', image, offset)[0]+PROGRAM) & 0xffffffff)
        self.uc.mem_write(PROGRAM, bytes(image)+bytes(bss))
        self.entry = PROGRAM+entry
        if title:
            n = struct.unpack_from('>H', data, title)[0]
            self.title = data[title+2:title+2+2*n].decode('utf-16-be')
        self.icon = icon or None

    # ---------- calling the program ----------

    def send(self, message, parameter=0):
        """One call of the entry; its return value. Ends the program like the loader would."""
        if self.closed_program:
            raise Go1Error('The program has ended')
        result = self._enter(message, parameter)
        red = message in (GO1_PRESS | GO1_END, GO1_RELEASE | GO1_END)
        if self.exited or message == GO1_LONG | GO1_SOFT_RIGHT or (red and result != GO1_KEEP):
            self.close()
        return result

    def _enter(self, message, parameter):
        uc = self.uc
        uc.reg_write(UC_ARM_REG_CPSR, 0x3d3)                # SVC, ARM, interrupts off, E: big-endian data
        uc.reg_write(UC_ARM_REG_SP, STACK_TOP)
        uc.reg_write(UC_ARM_REG_LR, RETURN)
        for i, value in enumerate((API, message, parameter)):
            uc.reg_write(UC_ARM_REG_R0+i, value)
        try:
            uc.emu_start(self.entry, RETURN, count=self.budget)
        except UcError as exc:
            raise Go1Error(f'{exc} at pc {uc.reg_read(UC_ARM_REG_PC):#x}, lr {uc.reg_read(UC_ARM_REG_LR):#x}') from None
        if uc.reg_read(UC_ARM_REG_PC) != RETURN:
            raise Go1Error(f'Did not return within the budget (pc {uc.reg_read(UC_ARM_REG_PC):#x})')
        if uc.reg_read(UC_ARM_REG_SP) != STACK_TOP:
            raise Go1Error('Stack not balanced')
        return uc.reg_read(UC_ARM_REG_R0)

    def open(self):
        return self.send(GO1_OPEN)

    def close(self):
        """GO1_CLOSE, then the program is unloaded (its timer stops)."""
        if not self.closed_program:
            self.timer_ms = 0
            self._enter(GO1_CLOSE, 0)
            self.closed_program = True

    def key(self, code, long=False):
        """A short press and its release (long: press, long, long release)."""
        if long:
            for kind in (GO1_PRESS, GO1_LONG, GO1_LONG_RELEASE):
                if not self.closed_program:
                    self.send(kind | code)
            return
        self.send(GO1_PRESS | code)
        if not self.closed_program:
            self.send(GO1_RELEASE | code)

    def tick(self):
        """One expiry of the window timer. Time moves on by its delay, but at least
        tick_ms: the clock does not run with the guest's instructions, and on the
        phone a timer message with work behind it takes some 20-30 ms."""
        if not self.timer_ms:
            return False
        self.now += max(self.timer_ms, self.tick_ms)
        if not self.timer_periodic:
            self.timer_ms = 0
        self.send(GO1_TIMER, 7)
        return True

    def run_timer(self, ticks, until=None):
        """Up to ticks timer expiries, stopping early when until() is true or the
        timer stops; returns the number delivered."""
        for n in range(ticks):
            if self.closed_program or (until and until()) or not self.tick():
                return n
        return ticks

    # ---------- reading the guest ----------

    def screen(self):
        """The frame buffer as 176*220 RGB565 values, row by row."""
        return struct.unpack(f'>{WIDTH*HEIGHT}H', bytes(self.uc.mem_read(SCREEN, WIDTH*HEIGHT*2)))

    def pixel(self, x, y):
        return struct.unpack('>H', bytes(self.uc.mem_read(SCREEN+(y*WIDTH+x)*2, 2)))[0]

    def save_png(self, path):
        from PIL import Image
        image = Image.new('RGB', (WIDTH, HEIGHT))
        image.putdata([((p >> 11) << 3, ((p >> 5) & 63) << 2, (p & 31) << 3) for p in self.screen()])
        image.save(path)

    def allocations_freed(self):
        return not self.app_heap.blocks and not self.static_heap.blocks

    def _wide(self, address):
        raw = bytes(self.uc.mem_read(address, 1024))
        end = next(i for i in range(0, len(raw), 2) if raw[i:i+2] == b'\0\0')
        return raw[:end].decode('utf-16-be')

    def _ascii(self, address, limit=512):
        raw = bytes(self.uc.mem_read(address, limit))
        return raw[:raw.index(0)].decode('latin-1')

    def _name(self, path):
        """The card's spelling of a path (FAT names ignore case)."""
        lower = path.lower()
        return next((n for n in self.files if n.lower() == lower), path)

    # ---------- the API ----------

    def _call(self, uc, address, size, user):
        name = FUNCTIONS[(address-self._stub(0))//4]
        args = [uc.reg_read(UC_ARM_REG_R0+i) for i in range(4)]
        stack = uc.reg_read(UC_ARM_REG_SP)
        result = getattr(self, 'api_'+name)(*args, stack)
        uc.reg_write(UC_ARM_REG_R0, (result or 0) & 0xffffffff)

    def api_alloc(self, size, *_):
        result = self.app_heap.alloc(size) if 0 < size <= 0x1000000 and size+POOL_MARGIN <= self.app_heap.largest() else 0
        if result:
            self.allocated.append(result)
        return result

    def api_alloc_static(self, size, *_):
        result = self.static_heap.alloc(size) if 0 < size and size+STATIC_KEEP <= self.static_heap.largest() else 0
        if result:
            self.allocated.append(result)
        return result

    def api_free(self, block, *_):
        if block:
            if not (self.app_heap.free(block) or self.static_heap.free(block)):
                raise Go1Error(f'free of {block:#x}, not an allocation')
            self.freed.append(block)

    def api_heap_free(self, *_):
        largest = self.app_heap.largest()
        return largest-POOL_MARGIN if largest > POOL_MARGIN else 0

    def _open(self, path, mode):
        name = self._name(path)
        self.opens.append((name, mode))
        if mode == 'create' or (mode == 'append' and name not in self.files):
            self.files[name] = b''
        if name not in self.files:
            return 0
        handle = self.next_handle
        self.next_handle += 1
        self.handles[handle] = [name, len(self.files[name]) if mode == 'append' else 0, mode != 'read']
        return handle

    def api_open(self, path, *_): return self._open(self._ascii(path), 'read')
    def api_open_wide(self, path, *_): return self._open(self._wide(path), 'read')
    def api_create(self, path, *_): return self._open(self._wide(path), 'create')
    def api_open_update(self, path, *_): return self._open(self._wide(path), 'update')
    def api_open_append(self, path, *_): return self._open(self._wide(path), 'append')

    def api_file_size(self, handle, *_):
        return len(self.files[self.handles[handle][0]]) if handle in self.handles else GO1_ERROR

    def api_read(self, handle, buffer, size, *_):
        if handle not in self.handles:
            return GO1_ERROR
        entry = self.handles[handle]
        chunk = self.files[entry[0]][entry[1]:entry[1]+size]
        self.uc.mem_write(buffer, chunk)
        entry[1] += len(chunk)
        return len(chunk)

    def api_write(self, handle, data, size, *_):
        if handle not in self.handles or not self.handles[handle][2]:
            return GO1_ERROR
        name, at, _ = self.handles[handle]
        chunk = bytes(self.uc.mem_read(data, size))
        old = self.files[name]
        self.files[name] = old[:at]+chunk+old[at+len(chunk):]
        self.handles[handle][1] = at+len(chunk)
        self.writes.append((name, chunk))
        return len(chunk)

    def api_seek(self, handle, offset, *_):
        if handle not in self.handles or offset > len(self.files[self.handles[handle][0]]):
            return 1
        self.handles[handle][1] = offset
        return 0

    def api_close(self, handle, *_):
        if self.handles.pop(handle, None) is not None:
            self.closed += 1

    def api_remove(self, path, *_):
        return 0 if self.files.pop(self._name(self._wide(path)), None) is not None else 5

    def api_make_dir(self, path, *_):
        folders = self.__dict__.setdefault('folders', set())
        name = self._wide(path).lower()
        if name in folders:
            return 0x10
        folders.add(name)
        return 0

    def api_rename(self, old, new, *_):
        old, new = self._name(self._wide(old)), self._wide(new)
        if old not in self.files or self._name(new) in self.files:
            return 5
        self.files[new] = self.files.pop(old)
        return 0

    def _found(self, entry, name):
        """Go1FindEntry: u32 size, u32 attributes, UCS-2 long name."""
        self.uc.mem_write(entry, struct.pack('>II', len(self.files[name]), 0x20)+(name.rpartition('\\')[2]+'\0').encode('utf-16-be'))

    def api_find_first(self, pattern, entry, *_):
        folder, _, mask = self._wide(pattern).rpartition('\\')
        matches = sorted(n for n in self.files if n.rpartition('\\')[0].lower() == folder.lower()
                         and fnmatch.fnmatch(n.rpartition('\\')[2].lower(), mask.lower()))
        if not matches:
            return 0
        handle = 0x100+len(self.searches)
        self.searches[handle] = matches[1:]
        self._found(entry, matches[0])
        return handle

    def api_find_next(self, search, entry, *_):
        left = self.searches.get(search)
        if not left:
            return 7
        self._found(entry, left.pop(0))
        return 0

    def api_find_close(self, search, *_):
        self.searches.pop(search, None)

    def api_fill(self, x, y, width, height, stack):
        color = struct.unpack('>I', bytes(self.uc.mem_read(stack, 4)))[0] & 0xffff
        x1, y1 = min(WIDTH, x+width), min(HEIGHT, y+height)
        row = struct.pack('>H', color)*max(0, x1-x)
        for line in range(y, y1):
            self.uc.mem_write(SCREEN+(line*WIDTH+x)*2, row)

    def api_text(self, y, text, color, *_):
        self.texts.append(self._ascii(text, 256))

    def api_text_wide(self, y, text, color, *_):
        self.texts.append(self._wide(text))

    def api_text_at(self, x, y, text, color, *_):
        self.texts.append(self._wide(text))

    def api_exit(self, *_):
        self.exited = True

    def api_screen(self, *_):
        return SCREEN

    def api_flush(self, x, y, width, height, *_):
        if x < WIDTH and y < HEIGHT and width and height:
            self.flushes.append((x, y, min(width, WIDTH-x), min(height, HEIGHT-y)))

    def api_timer(self, ms, periodic, *_):
        self.timer_ms, self.timer_periodic = ms, periodic
        if ms:
            self.timers.append((ms, periodic))
        return 7 if ms else 0

    def api_ms(self, *_):
        return self.now & 0xffffffff

    def api_clock(self, *_):
        return self.clock_seconds+self.now//1000

    def api_net_start(self, *_): return 0
    def api_net_state(self, *_): return 0
    def api_dns(self, *_): return 0
    def api_tcp_open(self, *_): return 0
    def api_tcp_connect(self, *_): return GO1_ERROR
    def api_tcp_send(self, *_): return GO1_ERROR
    def api_tcp_recv(self, *_): return GO1_ERROR
    def api_tcp_close(self, *_): return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('program', type=Path)
    parser.add_argument('--file', action='append', default=[], metavar='E:\\NAME=PATH', help='a file on the card (repeatable)')
    parser.add_argument('--ticks', type=int, default=300)
    parser.add_argument('--keys', default='', help='keys after GO1_OPEN, e.g. "ok,down,ok"')
    parser.add_argument('--shot', type=Path, help='PNG of the screen at the end')
    args = parser.parse_args()
    files = {}
    for item in args.file:
        name, _, path = item.partition('=')
        files[name] = Path(path).read_bytes()
    host = Go1Host(args.program.read_bytes(), files)
    host.open()
    codes = {'up': GO1_UP, 'down': GO1_DOWN, 'left': GO1_LEFT, 'right': GO1_RIGHT, 'ok': GO1_OK,
             'soft_left': GO1_SOFT_LEFT, 'soft_right': GO1_SOFT_RIGHT, 'end': GO1_END, 'star': GO1_STAR,
             'hash': GO1_HASH, **GO1_DIGITS}
    for key in filter(None, args.keys.split(',')):
        host.key(codes[key])
    host.run_timer(args.ticks)
    if args.shot:
        host.save_png(args.shot)
    print('\n'.join(host.texts[-20:]))


if __name__ == '__main__':
    main()
