# Klavisch Java

Своя Java-машина (J2ME: CLDC 1.1, MIDP 2.0) для кнопочного телефона **Explay B220**
(процессор SC6600L, ядро ARMv4T, экран 176×220).

Машина — программа формата GO1 (`JAVA.GO1`), которая лежит на карте памяти и
запускается загрузчиком «Приложения» из модифицированной прошивки телефона:
**[mathyber/explay-b220](https://github.com/mathyber/explay-b220)**. Через GO1 API
этой прошивки машина получает память, файлы, экран, клавиши, таймер и сеть.

На телефоне работают Opera Mini 4.2/4.4 и «Газила». Тяжёлым играм не хватает
процессора (около 5 млн инструкций в секунду) или памяти (около 1,4 МБ).

## Устройство

- интерпретатор с быстрыми формами команд и JIT горячих методов в код ARM;
- сборщик мусора с уплотнением кучи;
- своя библиотека классов на Java (`lib/`): `java.lang`, `java.util`, `java.io`,
  `lcdui` с `game`, RMS, Nokia UI, `javax.microedition.io`, Bluetooth и другие;
- PNG и JPEG, распаковка JAR, растровые шрифты MIDP.

| Папка | Что там |
|---|---|
| `src/` | машина на C: `interp.c`, `jit.c`, `heap.c`, `class.c`, `native.c`, `midp.c`, `jar.c`, `jpeg.c`, `io.c`; `phone_main.c` — программа GO1, `host_main.c` — сборка для Windows |
| `lib/` | библиотека классов (исходники на Java) |
| `sdk/` | интерфейс GO1 из репозитория прошивки: `go1.h`, скрипт компоновки, `aeabi_v4t.S` |
| `tools/` | загрузка входных данных, сборка, шрифты, `go1host` (GO1 без прошивки), `jar_report` |
| `tests/` | тесты: `programs/` против JDK на ПК, `iotests/` — графика, файлы, JIT; `test_phone.py` — машина на модели процессора телефона |
| `apps/`, `midlets/` | небольшие программы и MIDlet'ы для тестов |
| `docs/` | [J2ME_RU.md](docs/J2ME_RU.md) — устройство, библиотека, проверенные игры, история; [JVM_SPEED_RU.md](docs/JVM_SPEED_RU.md) — скорость и JIT |

| `deps/`, `build/` | скачанные входные данные и результаты сборки (не в git) |

`sdk/` — копия из [explay-b220](https://github.com/mathyber/explay-b220)
(`patches/go1.h`, `patches/native_app.ld`, `patches/aeabi_v4t.S`). Если GO1 API
меняется там, её нужно обновить здесь.

## Сборка

Нужны Windows и Python 3.13.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m tools.fetch_inputs
.\.venv\Scripts\python.exe -m tools.build_java
```

`fetch_inputs` скачивает в `deps/` Zig 0.13.0 и JDK Temurin 25 (оба проверяются
по SHA-256). Шрифт Nokia Standard Multiscript здесь не распространяется: если
положить `NokiaStandardMultiscript.ttf` в `deps/fonts/`, шрифты MIDP делаются из
него, иначе из Tahoma или Arial Windows.

Результат в `build/`. На карту памяти телефона:

| Файл | Куда |
|---|---|
| `JAVA.GO1` | `E:\APPS\` |
| `JAVALIB.JAR` | корень карты |
| игры `*.jar` | `E:\JAVA\` |

`--log` добавляет `JAVALOG.GO1` — та же машина, пишет журнал `E:\JAVA.LOG`
(этапы запуска, чтение классов, сборка мусора, долгие такты). `--no-jit` — только
интерпретатор.

## Тесты

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -t .
```

- `test_jvm` — машина, собранная для Windows, выполняет программы из
  `tests/programs/` и сравнивается с JVM из JDK; графика, файлы, распаковка и
  MIDlet'ы проверяются по контрольным суммам.
- `test_phone` — сам `JAVA.GO1` в Unicorn на модели **ARMv4T** (TI925T), как ядро
  B220, с GO1 API на Python ([tools/go1host.py](tools/go1host.py)) вместо прошивки:
  список игр, консоль, MIDlet с клавишами, JIT против интерпретатора, красная
  клавиша, освобождение памяти. Модель ARMv4T важна: на ARM926 код с
  возвратом `pop {pc}` в Thumb работает, а на телефоне перезагружает его.

`go1host` можно запускать и вручную:

```powershell
.\.venv\Scripts\python.exe -m tools.go1host build\JAVA.GO1 --file E:\JAVALIB.JAR=build\JAVALIB.JAR --file "E:\JAVA\game.jar=game.jar" --keys ok --ticks 300 --shot screen.png
```

Что нужно игре из библиотеки: `python -m tools.jar_report game.jar`.
