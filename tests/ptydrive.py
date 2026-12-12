"""Drive the curses UI in a real pseudo-terminal and render it with pyte."""
import os, pty, select, sys, time, signal
import pyte

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Term:
    def __init__(self, args, cols=100, rows=30, env_home=None):
        self.screen = pyte.Screen(cols, rows)
        self.stream = pyte.ByteStream(self.screen)
        env = dict(os.environ, TERM="xterm-256color", LINES=str(rows), COLUMNS=str(cols), ESCDELAY="25")
        if env_home:
            env["XDG_DATA_HOME"] = env_home
            env["XDG_CONFIG_HOME"] = env_home
        pid, fd = pty.fork()
        if pid == 0:
            os.chdir(ROOT)
            os.execvpe(sys.executable, [sys.executable, "-m", "hollowcrown"] + args, env)
        self.pid, self.fd = pid, fd
        import fcntl, termios, struct
        fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
        self.pump(1.0)

    def pump(self, t=0.3):
        end = time.time() + t
        while time.time() < end:
            r, _, _ = select.select([self.fd], [], [], 0.05)
            if r:
                try:
                    data = os.read(self.fd, 65536)
                except OSError:
                    return False
                if not data:
                    return False
                self.stream.feed(data)
        return True

    def send(self, keys, t=0.25):
        for k in keys:
            os.write(self.fd, k.encode() if isinstance(k, str) else k)
            self.pump(0.04)
        self.pump(t)

    def text(self):
        return "\n".join(self.screen.display)

    def show(self, label=""):
        print(f"----- {label} -----")
        print(self.text())

    def alive(self):
        try:
            pid, st = os.waitpid(self.pid, os.WNOHANG)
            return pid == 0
        except ChildProcessError:
            return False

    def kill(self):
        try:
            os.kill(self.pid, signal.SIGTERM)
        except OSError:
            pass


KEYS = {(-1, 0): "h", (1, 0): "l", (0, -1): "k", (0, 1): "j",
        (-1, -1): "y", (1, -1): "u", (-1, 1): "b", (1, 1): "n"}


def path_keys(level, start, goal_fn):
    """BFS over a Level; returns the vi-key string to walk from start to goal."""
    from collections import deque
    prev = {start: None}
    q = deque([start])
    while q:
        cur = q.popleft()
        if goal_fn(*cur) and cur != start:
            keys = []
            while prev[cur] is not None:
                p = prev[cur]
                keys.append(KEYS[(cur[0] - p[0], cur[1] - p[1])])
                cur = p
            return "".join(reversed(keys))
        for (dx, dy) in KEYS:
            n = (cur[0] + dx, cur[1] + dy)
            if n in prev or not level.in_bounds(*n):
                continue
            t = level.tile(*n)
            if not (level.walkable(*n) or t == "+") or (t in "1234567" and not goal_fn(*n)):
                continue
            prev[n] = cur
            q.append(n)
    return None
