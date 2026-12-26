# SPDX-License-Identifier: GPL-3.0-or-later
"""The questions themselves: a reference solution passes every program test, a wrong one does not."""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from probes import quality_extra as X
OK = {
"py_lru": """class TTLCache:
    def __init__(s, n, ttl, clock): s.n, s.ttl, s.c, s.d = n, ttl, clock, {}
    def _purge(s): s.d = {k: v for k, v in s.d.items() if s.c() - v[1] < s.ttl}
    def get(s, k, default=None):
        s._purge()
        if k not in s.d: return default
        v = s.d.pop(k); s.d[k] = v; return v[0]
    def put(s, k, v):
        s._purge(); s.d.pop(k, None)
        while len(s.d) >= s.n: s.d.pop(next(iter(s.d)))
        s.d[k] = (v, s.c())""",
"py_toposort": """import heapq
def topo(deps):
    need = {k: set(v) for k, v in deps.items()}
    for v in deps.values():
        for x in v: need.setdefault(x, set())
    out = []
    while need:
        r = sorted(k for k, v in need.items() if not v)
        if not r: raise ValueError
        out.append(r[0]); del need[r[0]]
        for v in need.values(): v.discard(r[0])
    return out""",
"py_expr": """import re
def evaluate(s):
    t = re.findall(r'\\d*\\.\\d+|\\d+\\.?|\\S', s); p = [0]
    def peek(): return t[p[0]] if p[0] < len(t) else None
    def nxt(): p[0] += 1; return t[p[0]-1] if p[0] <= len(t) else None
    def add():
        v = mul()
        while peek() in ('+', '-'): v = v + mul() if nxt() == '+' else v - mul()
        return v
    def mul():
        v = un()
        while peek() in ('*', '/'): v = v * un() if nxt() == '*' else v / un()
        return v
    def un():
        if peek() == '-': nxt(); return -un()
        return pw()
    def pw():
        b = atom()
        if peek() == '^': nxt(); return b ** un()
        return b
    def atom():
        x = nxt()
        if x == '(':
            v = add()
            if nxt() != ')': raise ValueError
            return v
        if x is None: raise ValueError
        return float(x)
    v = add()
    if peek() is not None: raise ValueError
    return v""",
"py_async": """import asyncio
async def gather_limited(fs, limit):
    s = asyncio.Semaphore(limit)
    async def one(f):
        async with s: return await f()
    ts = [asyncio.ensure_future(one(f)) for f in fs]
    try: return await asyncio.gather(*ts)
    except BaseException:
        for t in ts: t.cancel()
        await asyncio.gather(*ts, return_exceptions=True); raise""",
"qt_model": """from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
class PointsModel(QAbstractTableModel):
    def __init__(s, pts, parent=None): super().__init__(parent); s.p = [list(map(float, x)) for x in pts]
    def rowCount(s, parent=QModelIndex()): return 0 if parent.isValid() else len(s.p)
    def columnCount(s, parent=QModelIndex()): return 0 if parent.isValid() else 2
    def headerData(s, n, o, role=Qt.ItemDataRole.DisplayRole): return 'xy'[n] if o == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole else None
    def data(s, i, role=Qt.ItemDataRole.DisplayRole): return f'{s.p[i.row()][i.column()]:.3f}' if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole) else None
    def flags(s, i): return super().flags(i) | Qt.ItemFlag.ItemIsEditable
    def setData(s, i, v, role=Qt.ItemDataRole.EditRole):
        try: s.p[i.row()][i.column()] = float(v)
        except ValueError: return False
        s.dataChanged.emit(i, i); return True
    def add_point(s, x, y): n = len(s.p); s.beginInsertRows(QModelIndex(), n, n); s.p.append([float(x), float(y)]); s.endInsertRows()""",
"qt_debounce": """from PySide6.QtCore import QObject, QTimer, Signal
class Debouncer(QObject):
    fired = Signal(str)
    def __init__(s, ms, parent=None): super().__init__(parent); s.t = QTimer(s); s.t.setSingleShot(True); s.t.setInterval(ms); s.t.timeout.connect(lambda: s.fired.emit(s.x)); s.x = ''
    def push(s, x): s.x = x; s.t.start()""",
"db_window": """from collections import deque
def window_max(a, k):
    q, out = deque(), []
    for i, x in enumerate(a):
        while q and a[q[-1]] <= x: q.pop()
        q.append(i)
        if q[0] <= i - k: q.popleft()
        if i >= k - 1: out.append(a[q[0]])
    return out""",
"db_defaults": """class Basket:
    def __init__(self, prices=None): self.prices = dict(prices or {}); self.items = []
    def set_price(self, name, p): self.prices[name] = p
    def add(self, name, qty=1): self.items.append((name, qty))
    def total(self): return sum(self.prices[n] * q for n, q in self.items)""",
"fit_nonlinear": """import numpy as np
def fit(t, y):
    def lin(k): M = np.c_[np.exp(-k*t), np.ones_like(t)]; c, *_ = np.linalg.lstsq(M, y, rcond=None); return ((M@c-y)**2).sum(), c
    ks = np.geomspace(.01, 20, 400); i = int(np.argmin([lin(k)[0] for k in ks])); a, b = ks[max(i-1, 0)], ks[min(i+1, 399)]
    for _ in range(80):
        m, n = a + (b-a)*.382, a + (b-a)*.618
        if lin(m)[0] < lin(n)[0]: b = n
        else: a = m
    k = (a+b)/2; c = lin(k)[1]; return float(c[0]), float(k), float(c[1])""",
"la_solve": """def solve(A, b):
    n = len(A); M = [list(map(float, r)) + [float(v)] for r, v in zip(A, b)]
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(M[r][i])); M[i], M[p] = M[p], M[i]
        if abs(M[i][i]) < 1e-12: raise ValueError
        for r in range(i+1, n):
            f = M[r][i] / M[i][i]
            for c in range(i, n+1): M[r][c] -= f * M[i][c]
    x = [0]*n
    for i in reversed(range(n)): x[i] = (M[i][n] - sum(M[i][j]*x[j] for j in range(i+1, n))) / M[i][i]
    return x"""}


def available(it):
    import importlib.util as u
    return not (it["qt"] and not (u.find_spec("PySide6") or u.find_spec("PyQt6"))) and not ("numpy" in it["tests"] and not u.find_spec("numpy"))


class Questions(unittest.TestCase):
    def test_programs(self):
        P = {x["label"]: x for x in X.programs() if x["kind"] == "code"}; self.assertEqual(set(P), set(OK))
        for k, it in P.items():
            if available(it):
                with self.subTest(k): self.assertEqual(X.check(it, f"```python\n{OK[k]}\n```"), (True, ""))
        for k in ("db_window", "db_defaults"): self.assertFalse(X.check(P[k], "```python\n" + P[k]["messages"][0]["content"].split("```python\n")[1])[0], "the given bug must fail")

    def test_numbers_are_read(self):
        it = {"kind": "num", "answer": 1.8e-8, "rel": 0.02, "tol": 0}
        for t in ("**ANSWER: 1.80 × 10^-8**", "ANSWER: $1.8\\times 10^{-8}$", "ANSWER: 1.8e-8", "ANSWER: 1.8 × 10⁻⁸ mol/L"): self.assertTrue(X.check(it, t)[0], t)
        self.assertFalse(X.check(it, "1.8e-8")[0]); self.assertTrue(X.check({**it, "answer": -2714.5}, "ANSWER: −2,714.5")[0])

    def test_rules(self):
        r = {x["label"]: x["f"] for x in X.instructions()}
        self.assertTrue(r["if_correct"]("WRONG, 6.98")); self.assertFalse(r["if_correct"]("WRONG, 8.00")); self.assertTrue(r["if_json"]('{"primes":[53,59,61,67,71,73],"sum":384,"even_count":0}'))
        self.assertTrue(r["if_bullets"]("- a\n- b\n- c\n- d")); self.assertFalse(r["if_noletter"]("the sea waves keep on rolling under the bright moon"))

    def test_projects_start_broken(self):
        for k, (_, files) in X.REPOS.items(): self.assertNotIn("ALL PASSED", X.run_repo(files), k)


if __name__ == "__main__": unittest.main()
