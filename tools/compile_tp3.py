#!/usr/bin/env python3
"""Compile a Turbo Pascal 3 source under CP/M using tnylpo.

TP3 has no command-line compiler:
TURBO.COM is a full-screen IDE, so we drive its single-letter menus
through tnylpo's line-mode console (-b) attached to a pseudo terminal.

Usage:
    python3 tp3_compile.py <MAINFILE> [WORKDIR]

WORKDIR must contain lowercase host filenames: turbo.com, turbo.msg,
turbo.ovr plus the source (<mainfile>.pas) and any $I includes. tnylpo maps
CP/M names such as FORMAT.PAS to lowercase host files. The script checks
for the lowercase source before starting Turbo and fails early if missing.

Output is <MAINFILE>.COM in WORKDIR.
"""

import os
import pty
import select
import sys
import time


def compile_pascal(name: str, workdir: str) -> bool:
    """Run the TP3 IDE and compile <name>.PAS to <name>.COM.

    Returns True when the compiler reported success.
    """
    source = os.path.join(workdir, name.lower() + ".pas")
    if not os.path.isfile(source):
        hint = ""
        if os.path.isdir(workdir):
            wanted = os.path.basename(source)
            for entry in os.listdir(workdir):
                if entry.lower() == wanted and entry != wanted:
                    hint = (
                        "\nFound " + os.path.join(workdir, entry) +
                        ", but tnylpo needs lowercase host filenames."
                    )
                    break
        print("Source file not found: " + source + hint, file=sys.stderr)
        return False

    # A pty is the trick: tnylpo's -b (line mode) console reads keystrokes
    # from stdin, while a plain pipe makes TURBO redraw menus in a tight
    # loop. With a pty, each write() is delivered like a real key press.
    master, slave = pty.openpty()

    pid = os.fork()
    if pid == 0:
        # Child: become the terminal's foreground process and exec tnylpo.
        os.setsid()
        os.dup2(slave, 0)  # stdin  <- pty
        os.dup2(slave, 1)  # stdout -> pty
        os.dup2(slave, 2)  # stderr -> pty
        os.chdir(workdir)
        # tnylpo opens the command file with the literal spelling given,
        # hence lowercase "turbo" needs lowercase turbo.com on disk.
        os.execvpe("tnylpo", ["tnylpo", "-b", "turbo"], os.environ.copy())
    os.close(slave)  # parent keeps only the master end

    buffer = bytearray()

    def read_for(seconds: float) -> None:
        """Drain pty output for a fixed time (menus are redrawn often)."""
        end = time.time() + seconds
        while time.time() < end:
            readable, _, _ = select.select([master], [], [], 0.05)
            if not readable:
                continue
            try:
                chunk = os.read(master, 65536)
            except OSError:
                return  # child closed the pty
            if not chunk:
                return
            buffer.extend(chunk)

    def send(keys: str, wait: float = 1.0) -> None:
        """Type keys, then let TURBO settle before the next command."""
        os.write(master, keys.encode())
        read_for(wait)

    # --- drive the IDE -------------------------------------------------
    read_for(1.5)          # splash screen + terminal identification
    send("Y")              # "Include error messages?" -> load TURBO.MSG
    send("M")              # main menu: set Main file
    send(name + "\r")      # filename prompt; terminate <name> with <CR>
    send("O")              # main menu: compiler Options
    send("C")              # output -> Com-file (instead of memory)
    send("Q")              # Quit the options submenu
    send("C", 4.0)         # main menu: Compile (writes <name>.com)

    transcript = bytes(buffer).decode("utf-8", "replace")
    ok = "Compiling  --> A:" in transcript and "Error" not in transcript
    if not ok:
        print(transcript[-2000:])

    send("Q")              # main menu: Quit
    try:
        os.kill(pid, 9)    # make sure no CP/M process is left behind
    except ProcessLookupError:
        pass
    return ok


def main() -> None:
    if len(sys.argv) not in (2, 3):
        print(__doc__)
        sys.exit(2)
    name = sys.argv[1].upper()
    if name.endswith(".PAS"):
        name = name[:-4]
    workdir = sys.argv[2] if len(sys.argv) == 3 else os.getcwd()

    ok = compile_pascal(name, workdir)
    print(f"{name.lower()}.com: {'PASS' if ok else 'FAIL'}")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
