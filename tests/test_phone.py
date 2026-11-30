"""JAVA.GO1 as the phone runs it: ARM/Thumb code on the ARMv4T model (TI925T) in
Unicorn, with the GO1 API of tools/go1host.py instead of the firmware's loader.
"""
import io
import struct
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

from tools.build_java import build_app, build_vm, library_jar
from tools.build_jvm import build_host, build_library
from tools.go1host import (GO1_DOWN, GO1_END, GO1_LONG, GO1_OK, GO1_PRESS, GO1_RELEASE, GO1_RIGHT,
                           GO1_SOFT_RIGHT, Go1Host)
from tools.paths import JDK, ROOT, ZIG

TOOLS = (JDK/'javac.exe').exists() and ZIG.exists()


@unittest.skipUnless(TOOLS, 'Run python -m tools.fetch_inputs first')
class PhoneTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        build_library()
        cls.vm = build_vm()
        cls.library = library_jar()

    def host(self, files):
        return Go1Host(self.vm, {'E:\\JAVALIB.JAR': self.library, **files})

    def console(self, host):
        return ''.join(dict.fromkeys(host.texts))  # wrapped lines, in order

    def test_runs_a_program_from_jars(self):
        host = self.host({'E:\\APP.JAR': build_app([ROOT/'apps/Hello.java'], 'Hello')})
        host.open()
        self.assertEqual(host.title, 'Java')
        self.assertEqual(host.timers[0], (1, 0))  # one-shot; each tick arms the next
        host.run_timer(200, until=lambda: '[finished]' in host.texts)
        for line in ('B220 + GO1 JVM', 'fib(15) = 610', '[n0, n1, n4, n9, n16]', 'thread sum 6', 'slept true', '[finished]'):
            self.assertIn(line, host.texts)
        host.key(GO1_OK)  # OK after the end exits; closing frees everything
        self.assertTrue(host.closed_program)
        self.assertTrue(host.allocations_freed())
        self.assertEqual(host.closed, len([o for o in host.opens if o[0] in host.files]))

    def test_lists_jars_and_returns_to_the_list(self):
        hello = build_app([ROOT/'apps/Hello.java'], 'Hello')
        host = self.host({'E:\\JAVA\\Zeta Hello.jar': hello, 'E:\\JAVA\\NOTES.TXT': b'not a game',
                          'E:\\JAVA\\Игра.JAR': hello, 'E:\\APP.JAR': b'not used while JAVA has games'})
        host.open()
        # Sorted by name, ".jar" hidden, no other files; no timer while the list shows.
        self.assertEqual(host.texts[-3:], ['Java', 'Zeta Hello', 'Игра'])
        self.assertEqual(host.searches, {})
        self.assertEqual(host.timers, [])
        host.key(GO1_DOWN)
        self.assertEqual(host.texts[-3:], ['Java', 'Zeta Hello', 'Игра'])
        host.send(GO1_PRESS | GO1_OK)
        self.assertIn(('E:\\JAVA\\Игра.JAR', 'read'), host.opens)
        self.assertNotIn('E:\\APP.JAR', [name for name, _ in host.opens])
        host.run_timer(200, until=lambda: '[finished]' in host.texts)
        self.assertIn('fib(15) = 610', host.texts)
        host.key(GO1_OK)  # OK after the end: VM memory freed, the list again
        self.assertEqual(host.texts[-3:], ['Java', 'Zeta Hello', 'Игра'])
        self.assertFalse(host.closed_program)
        self.assertEqual(host.timer_ms, 0)  # no timer left running
        self.assertTrue(all(not periodic for _, periodic in host.timers))
        host.key(GO1_SOFT_RIGHT)  # right soft key on the list: out
        self.assertTrue(host.closed_program)
        self.assertTrue(host.allocations_freed())
        self.assertEqual(host.closed, len([o for o in host.opens if o[0] in host.files]))

    def test_list_shows_midlet_names_and_icons(self):
        from PIL import Image

        def png(size, mode, color):
            image = Image.new('RGBA', size, (0, 0, 0, 0))
            for x in range(1, size[0]-1):
                for y in range(1, size[1]-1):
                    image.putpixel((x, y), color)
            if mode == 'P':
                image = image.convert('P')
            out = io.BytesIO()
            image.save(out, 'PNG')
            return out.getvalue()

        def jar(manifest, entries, method):
            out = io.BytesIO()
            with zipfile.ZipFile(out, 'w', method) as archive:
                archive.writestr('META-INF/MANIFEST.MF', manifest)
                for name, data in entries.items():
                    archive.writestr(name, data)
            return out.getvalue()
        red = png((28, 28), 'P', (255, 0, 0, 255))        # MIDlet-Icon, stored, scaled down to 16x16
        green = png((20, 20), 'RGBA', (0, 255, 0, 255))   # icon field of MIDlet-1, deflated
        host = self.host({
            'E:\\JAVA\\a_long_file_name.jar': jar('Manifest-Version: 1.0\r\nMIDlet-Name: Игра\r\n'
                                                  ' Тест\r\nMIDlet-Icon: /icon.png\r\nMIDlet-1: X, , Main\r\n',
                                                  {'icon.png': red}, zipfile.ZIP_STORED),
            'E:\\JAVA\\b.jar': jar('MIDlet-1: Opera, /i.png, Main\r\nMIDlet-Name: Opera Mini\r\n',
                                   {'i.png': green}, zipfile.ZIP_DEFLATED),
            'E:\\JAVA\\c.jar': jar('Main-Class: Hello\r\n', {}, zipfile.ZIP_DEFLATED)})
        host.open()
        self.assertEqual(host.texts[-4:], ['Java', 'ИграТест', 'Opera Mini', 'c'])
        # Rows at y=28 and 50, icons at x=6, y+1: red scaled to the full 16x16, green 20x20 too.
        self.assertEqual(host.pixel(6+8, 29+8), 0xf800)
        self.assertEqual(host.pixel(6+8, 51+8), 0x07e0)
        self.assertEqual(host.pixel(6+8, 73+8), 0)  # no icon in the third row
        host.key(GO1_SOFT_RIGHT)
        self.assertTrue(host.allocations_freed())

    def test_says_where_to_put_jars(self):
        host = Go1Host(self.vm)
        host.open()
        self.assertEqual(host.texts[-4:], ['Java', 'No games', 'Put .jar files into', 'E:\\JAVA\\'])

    def test_runs_a_midlet_with_keys(self):
        host = self.host({'E:\\APP.JAR': build_app([ROOT/'apps/Bounce.java'], 'Bounce', True)})
        host.open()
        self.assertIn('Loading MIDlet...', host.texts)
        host.run_timer(120, until=lambda: len(host.flushes) >= 3)
        self.assertGreaterEqual(len(host.flushes), 3)
        # Frame buffer: navy background and white title glyphs (GameCanvas, flushGraphics).
        frame = host.screen()
        self.assertEqual(frame[100*176+5], 0x10c7)
        self.assertGreater(sum(1 for p in frame[:176*16] if p == 0xffff), 30)
        before = len(host.flushes)
        host.key(GO1_RIGHT)  # press and release go to the MIDlet
        host.run_timer(10)
        self.assertGreater(len(host.flushes), before)
        host.send(GO1_LONG | GO1_SOFT_RIGHT)  # long right soft key: GO1_CLOSE frees the VM
        self.assertTrue(host.closed_program)
        self.assertTrue(host.allocations_freed())

    def test_jit_output_matches_the_interpreter(self):
        """Hot loops compiled to ARM (src/jit.c) print what the PC interpreter prints,
        exceptions thrown from compiled code included."""
        host_vm = build_host()
        lib = ROOT/'build/lib'
        # BlitTest: the blits on the big-endian phone (half-word joins depend on byte order).
        for name in ('JitTest', 'JitTest2', 'JitTest3', 'JitTest4', 'BlitTest', 'CopyTest'):
            with self.subTest(program=name), tempfile.TemporaryDirectory() as folder:
                app = build_app([ROOT/f'tests/iotests/{name}.java'], name)
                jar = Path(folder)/'APP.JAR'
                jar.write_bytes(app)
                expected = subprocess.run([str(host_vm), '-cp', str(lib), '-jar', str(jar)],
                                          capture_output=True, text=True, timeout=300).stdout
                host = self.host({'E:\\APP.JAR': app})
                host.open()
                host.run_timer(600, until=lambda: '[finished]' in host.texts)
                self.assertIn('[finished]', host.texts, name)
                for line in expected.splitlines():  # the console wraps lines at 28 characters
                    for at in range(0, len(line), 28):
                        self.assertIn(line[at:at+28], host.texts, (name, line))

    def test_midlet_does_not_get_the_release_of_the_launching_key(self):
        host = self.host({'E:\\APP.JAR': build_app([ROOT/'tests/iotests/KeyRelease.java'], 'KeyRelease', True)})
        host.open()  # OK was pressed in the loader's list: the MIDlet starts
        host.run_timer(120, until=lambda: host.flushes)
        self.assertTrue(host.flushes)
        host.send(GO1_RELEASE | GO1_OK)  # its release: not the MIDlet's
        host.run_timer(20)
        self.assertNotIn('keyReleased', self.console(host))  # an uncaught Error would show its stack
        host.key(GO1_RIGHT)
        host.run_timer(40, until=lambda: 'keyReleased' in self.console(host))
        self.assertIn('KeyRelease$1.keyReleased', self.console(host))

    def red_key_run(self, main):
        sources = [ROOT/'tests/iotests/RedKey.java', ROOT/'tests/iotests/RedKeyStuck.java']
        host = self.host({'E:\\APP.JAR': build_app(sources, main, True)})
        host.open()
        host.run_timer(120, until=lambda: host.flushes)
        self.assertTrue(host.flushes)
        host.key(GO1_END)  # the VM answers GO1_KEEP and asks the MIDlet to end
        self.assertFalse(host.closed_program)
        return host

    def test_red_key_calls_destroy_app_and_ends_the_midlet(self):
        host = self.red_key_run('RedKey')
        host.run_timer(20)
        # destroyApp(true) ran, then the VM ended although a MIDlet thread still lives.
        self.assertIn(('E:\\DESTROY.TXT', b'bye'), host.writes)
        self.assertTrue(host.closed_program)
        self.assertTrue(host.allocations_freed())

    def test_red_key_closes_a_midlet_whose_destroy_app_hangs(self):
        host = self.red_key_run('RedKeyStuck')
        start = host.now
        host.run_timer(200)
        self.assertIn(('E:\\DESTROY.TXT', b'bye'), host.writes)
        self.assertTrue(host.closed_program)
        self.assertGreaterEqual(host.now-start, 3000)  # after the 3 s grace time, not before
        self.assertTrue(host.allocations_freed())

    def test_interpreter_only_build_runs_too(self):
        host = Go1Host(build_vm(['JVM_NO_JIT']), {'E:\\JAVALIB.JAR': self.library,
                                                  'E:\\APP.JAR': build_app([ROOT/'tests/iotests/JitTest.java'], 'JitTest')})
        host.open()
        host.run_timer(600, until=lambda: '[finished]' in host.texts)
        self.assertIn('[finished]', host.texts)


class Armv4tTests(unittest.TestCase):
    """The host's CPU behaves like the B220's, not like an ARM926."""

    def test_a_load_into_pc_does_not_switch_to_thumb(self):
        """pop {pc} with an odd address: ARMv5 switches to Thumb, ARMv4T stays in ARM.
        compiler-rt's division helpers returned that way to Thumb callers and reset the phone."""
        from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_MODE_BIG_ENDIAN
        from unicorn.arm_const import UC_ARM_REG_CPSR, UC_ARM_REG_PC, UC_ARM_REG_SP, UC_CPU_ARM_TI925T
        uc = Uc(UC_ARCH_ARM, UC_MODE_ARM | UC_MODE_BIG_ENDIAN)
        uc.ctl_set_cpu_model(UC_CPU_ARM_TI925T)
        uc.mem_map(0, 0x10000)
        # mov r1, #0x200; add r1, r1, #1; push {r1}; pop {pc}  ...  0x200: b .
        uc.mem_write(0x100, struct.pack('>4I', 0xe3a01c02, 0xe2811001, 0xe92d0002, 0xe8bd8000))
        uc.mem_write(0x200, struct.pack('>I', 0xeafffffe))
        uc.reg_write(UC_ARM_REG_CPSR, 0x3d3)
        uc.reg_write(UC_ARM_REG_SP, 0x8000)
        uc.emu_start(0x100, 0xffff, count=6)
        self.assertEqual(uc.reg_read(UC_ARM_REG_PC) & ~1, 0x200)
        self.assertFalse(uc.reg_read(UC_ARM_REG_CPSR) & 0x20)


if __name__ == '__main__':
    unittest.main()
