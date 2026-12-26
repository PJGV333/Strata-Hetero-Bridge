# SPDX-License-Identifier: GPL-3.0-or-later
"""A second, harder set of questions, each with one answer a program can check: science (computed here with independent formulas), code (run
against tests), instructions (checked by rule), tools and a multi-turn task. Synthetic: no private data. Used to compare quantisations.

  python3 -m probes.quality_extra --port 8095 --out result.json [--effort high] [--seed 1] [--temperature 0] [--only prefix]
"""
from __future__ import annotations
import argparse, json, math, os, re, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path
from probes import quality_suite as Q
R = 8.314462618; F = 96485.33212
END = " Work it out, then give the result on the last line as: ANSWER: <number>"


def bisect(f, a, b):
    for _ in range(200):
        m = (a + b) / 2
        if (f(a) < 0) == (f(m) < 0): a = m
        else: b = m
    return (a + b) / 2


def num(label, q, answer, rel=0.01, tol=0.0): return {"label": label, "kind": "num", "messages": [{"role": "user", "content": q + END}], "answer": answer, "rel": rel, "tol": tol}
def code(label, q, tests, qt=False): return {"label": label, "kind": "code", "qt": qt, "messages": [{"role": "user", "content": q + " Reply with one ```python block holding the complete code; it must not run anything when imported."}], "tests": tests}
def rule(label, q, f): return {"label": label, "kind": "rule", "messages": [{"role": "user", "content": q}], "f": f}


def science():
    K = 1.8e-5; h = bisect(lambda x: x * x / (0.10 - x) - K, 1e-9, 0.099)
    kp = 0.144; x = bisect(lambda a: (2 * a) ** 2 / (1 - a) / (1 + a) * 1.0 - kp, 1e-9, 0.999)          # N2O4 = 2 NO2, total pressure 1 bar
    agcl = 1.8e-10; s = bisect(lambda z: z * (z + 0.010) - agcl, 0, 1e-3)
    ph3 = [7.5e-3, 6.2e-8, 4.8e-13]
    def charge(H): a = [H ** 3, ph3[0] * H * H, ph3[0] * ph3[1] * H, ph3[0] * ph3[1] * ph3[2]]; t = sum(a); return H + 0.10 - 1e-14 / H - 0.10 * (a[1] + 2 * a[2] + 3 * a[3]) / t      # 0.10 M NaH2PO4
    H = 10 ** -bisect(lambda p: charge(10 ** -p), 1, 13)
    vdw = R * 350 / (1.0e-3 - 4.267e-5) - 0.3640 / 1.0e-3 ** 2
    return [
        num("pc_arrhenius", "A reaction has k = 2.50e-3 1/s at 300.0 K and 4.10e-2 1/s at 340.0 K. What is its Arrhenius activation energy in kJ/mol? Use R = 8.314 J/(mol K).", R * math.log(4.10e-2 / 2.50e-3) / (1 / 300 - 1 / 340) / 1000),
        num("pc_second_order", "For A -> P with rate = k[A]^2, k = 0.0450 L/(mol s) and [A]0 = 0.800 mol/L. After how many seconds has 85.0 % of A reacted?", (1 / (0.8 * 0.15) - 1 / 0.8) / 0.045),
        num("pc_nernst", "A Zn|Zn2+ (0.0020 M) || Cu2+ (1.50 M)|Cu cell at 298.15 K has E0 = 1.100 V. What is its potential in volts (three decimals)?", 1.1 + R * 298.15 / (2 * F) * math.log(1.5 / 0.002), rel=0, tol=0.0015),
        num("pc_clausius", "The normal boiling point of a liquid is 353.2 K (1.000 atm) and its enthalpy of vaporisation, taken as constant, is 30.8 kJ/mol. What is its vapour pressure in atm at 320.0 K?", math.exp(-30800 / R * (1 / 320 - 1 / 353.2)), rel=0.015),
        num("pc_debye", "Using the Debye-Hueckel limiting law log10(gamma) = -0.509 |z+ z-| sqrt(I) in water at 298 K, what is the mean activity coefficient in 0.0030 mol/kg CaCl2?", 10 ** (-0.509 * 2 * math.sqrt(0.009)), rel=0.005),
        num("pc_particle", "An electron is in a one-dimensional box of length 1.20 nm with infinite walls. What wavelength in nm does the photon of the n = 2 to n = 3 transition have? Use h = 6.62607e-34, m = 9.10938e-31, c = 2.99792e8.", 8 * 9.10938e-31 * 2.99792e8 * (1.2e-9) ** 2 / (6.62607e-34 * 5) * 1e9),
        num("th_gibbs", "For a reaction dH = -92.2 kJ/mol and dS = -198.7 J/(mol K), both constant. What is ln K at 450 K?", -(-92200 + 450 * 198.7) / (R * 450), rel=0.03),
        num("th_kirchhoff", "A reaction has dH = -241.8 kJ/mol at 298 K and a constant dCp = -9.9 J/(mol K). What is dH at 800 K in kJ/mol (one decimal)?", -241.8 - 9.9 * 502 / 1000, rel=0, tol=0.11),
        num("th_carnot", "A Carnot heat pump keeps a room at 21.0 C while the outside is at -5.0 C and delivers 9.00 kW of heat. How many watts of work does it need?", 9000 * 26 / 294.15),
        num("th_adiabatic", "2.00 mol of an ideal monatomic gas at 400 K expand reversibly and adiabatically from 10.0 L to 25.0 L. How much work in joules does the gas do?", 2 * 1.5 * R * 400 * (1 - 0.4 ** (2 / 3))),
        num("th_vdw", "What pressure in bar does the van der Waals equation give for 1.000 mol of CO2 in 1.000 L at 350.0 K, with a = 0.3640 Pa m^6/mol^2 and b = 4.267e-5 m^3/mol?", vdw / 1e5),
        num("th_mixing", "50.0 g of ice at 0 C are put into 300 g of water at 40.0 C in an insulated vessel. What is the final temperature in C? Heat of fusion 334 J/g, specific heat of water 4.184 J/(g K).", (300 * 4.184 * 40 - 50 * 334) / (350 * 4.184)),
        num("eq_weak_acid", "What is the pH of 0.100 M acetic acid, Ka = 1.8e-5 (two decimals)?", -math.log10(h), rel=0, tol=0.012),
        num("eq_dimer", "N2O4(g) = 2 NO2(g) has Kp = 0.144 (standard pressure 1 bar) at some temperature. Starting from pure N2O4 at a constant total pressure of 1.00 bar, what fraction of it dissociates?", x),
        num("eq_common_ion", "What is the molar solubility of AgCl (Ksp = 1.8e-10) in 0.010 M NaCl? Give it in mol/L in scientific notation.", s, rel=0.02),
        num("eq_buffer", "How many mL of 0.200 M NaOH must be added to 100.0 mL of 0.150 M acetic acid (pKa 4.74) to reach pH 5.00? Ignore activity effects.", (lambda r: 0.015 * r / (1 + r) / 0.2 * 1000)(10 ** 0.26), rel=0.01),
        num("eq_phosphate", "What is the pH of 0.100 M NaH2PO4? Ka1 = 7.5e-3, Ka2 = 6.2e-8, Ka3 = 4.8e-13. Do not neglect the free H+ against the concentration of the salt (two decimals).", -math.log10(H), rel=0, tol=0.03),
        num("ma_integral", "What is the integral of x^2 exp(-x) from 0 to 3 (four decimals)?", 2 - 17 * math.exp(-3), rel=0, tol=1.1e-4),
        num("ma_count", "How many 8-letter strings over the alphabet {A, B, C} contain no two equal adjacent letters and start and end with the same letter?", 126, rel=0),
        num("ma_mod", "What is the remainder of 3^2026 divided by 1000?", pow(3, 2026, 1000), rel=0),
        num("ma_root", "The equation x = cos(x) + 0.5 has one real root. Give it with four decimals.", bisect(lambda z: z - math.cos(z) - 0.5, 0, 2), rel=0, tol=1.1e-4),
        num("la_det", "What is the determinant of the matrix [[2,-1,0,3],[1,4,-2,0],[0,3,1,-1],[5,0,2,1]]?", -119, rel=0),
        num("la_eig", "What is the largest eigenvalue of the symmetric matrix [[4,1,0],[1,3,1],[0,1,2]] (four decimals)?", 3 + math.sqrt(3), rel=0, tol=1.1e-4),
        num("la_lsq", "Fit y = a + b x by least squares to (0, 1.1), (1, 2.9), (2, 5.2), (3, 6.8), (4, 9.1). What is b (three decimals)?", 1.99, rel=0, tol=0.0011),
        num("fit_michaelis", "Exact data follow v = Vmax S / (Km + S): v = 3.0 at S = 2.0 and v = 5.0 at S = 6.0. What is Km?", 3.0, rel=0.002)]


LONG = '''class Ledger:
    def __init__(self): self.rows = []; self.tags = {}
    def add(self, who, amount, *tags):
        self.rows.append((who, amount)); i = len(self.rows) - 1
        for t in tags: self.tags.setdefault(t, set()).add(i)
        return i
    def undo(self):
        i = len(self.rows) - 1; self.rows.pop()
        for s in self.tags.values(): s.discard(i)
    def total(self, who=None, tag=None):
        idx = self.tags.get(tag, set()) if tag is not None else range(len(self.rows))
        return sum(self.rows[i][1] for i in idx if who is None or self.rows[i][0] == who)
class Audited(Ledger):
    def __init__(self): super().__init__(); self.log = []
    def add(self, who, amount, *tags):
        if amount < 0: tags = tags + ("refund",)
        i = super().add(who, amount, *tags); self.log.append(i * 2 if "refund" in tags else i); return i
    def total(self, who=None, tag=None):
        base = super().total(who, tag); return base - (super().total(who, "refund") if tag is None else 0)
L = Audited()
for n, (w, a) in enumerate([("ann", 40), ("bob", 25), ("ann", -10), ("cy", 7), ("bob", -5), ("ann", 12)]): L.add(w, a, "even" if n % 2 == 0 else "odd")
L.undo(); L.add("cy", 30, "odd", "refund")
print(L.total() * 1000 + L.total("ann") * 10 + L.total(tag="odd") + sum(L.log))'''


def long_answer():
    import io, contextlib
    b = io.StringIO()
    with contextlib.redirect_stdout(b): exec(LONG, {"__name__": "x"})
    return float(b.getvalue())


def programs():
    return [
        code("py_lru", "Write a class TTLCache(capacity, ttl, clock) with get(key, default=None) and put(key, value). It evicts the least recently used live entry when full; an entry expires when clock() - time_of_put >= ttl; expired entries never count towards the capacity; get refreshes recency but not the time.",
             "t=[0]\nc=TTLCache(2,10,lambda:t[0])\nc.put('a',1);c.put('b',2);assert c.get('a')==1\nc.put('c',3);assert c.get('b') is None and c.get('a')==1 and c.get('c')==3\nt[0]=10;assert c.get('a','x')=='x'\nc.put('d',4);c.put('e',5);assert c.get('d')==4 and c.get('e')==5\nt[0]=19;c.put('d',6);t[0]=21;assert c.get('d')==6 and c.get('e') is None"),
        code("py_toposort", "Write topo(deps) where deps maps a task to the list of tasks it needs. Return a list with every task after its needs; among those available always take the alphabetically smallest. Tasks that only appear as needs count too. Raise ValueError on a cycle.",
             "assert topo({'c':['a','b'],'b':['a'],'d':[]})==['a','b','c','d']\nassert topo({'z':['y'],'x':[]})==['x','y','z']\nassert topo({})==[]\ntry: topo({'a':['b'],'b':['a']}); assert 0\nexcept ValueError: pass"),
        code("py_expr", "Write evaluate(s) that evaluates an arithmetic expression string with + - * / ^ (power, right associative, binds tighter than unary minus), unary minus, parentheses, decimals and spaces, without eval or exec. Raise ValueError if it is malformed.",
             "assert evaluate('2+3*4')==14\nassert evaluate('-2^2')==-4\nassert evaluate('2^3^2')==512\nassert abs(evaluate('(1.5 - .5)*-3/2')+1.5)<1e-12\nassert evaluate('2^-1')==0.5\nfor b in ('2+','(1','1 2','','*3'):\n    try: evaluate(b); assert 0, b\n    except ValueError: pass"),
        code("py_async", "Write an async function gather_limited(factories, limit) that runs the coroutines made by the zero-argument callables with at most `limit` at once and returns their results in order; if one raises, cancel the others, wait for them to finish and re-raise.",
             "import asyncio\nn=[0,0]\nasync def w(i):\n    n[0]+=1;n[1]=max(n);await asyncio.sleep(.01);n[0]-=1;return i\nassert asyncio.run(gather_limited([lambda i=i:w(i) for i in range(9)],3))==list(range(9)) and n[1]==3\nlog=[]\nasync def slow():\n    try: await asyncio.sleep(3)\n    except asyncio.CancelledError: log.append(1); raise\nasync def bad(): await asyncio.sleep(.01); raise KeyError('x')\ntry: asyncio.run(gather_limited([slow,bad],2)); assert 0\nexcept KeyError: pass\nassert log==[1]"),
        code("qt_model", "With PySide6, write class PointsModel(QAbstractTableModel) holding a list of (x, y) floats given to the constructor: 2 columns with headers 'x' and 'y', values shown with 3 decimals, editable through setData with EditRole (reject text that is not a number, returning False), emitting dataChanged, and a method add_point(x, y) that inserts a row with the proper begin/end calls.",
             "m=PointsModel([(1,2)])\nE=Qt.ItemDataRole.EditRole;D=Qt.ItemDataRole.DisplayRole\nassert m.rowCount()==1 and m.columnCount()==2\nassert m.headerData(1,Qt.Orientation.Horizontal,D)=='y'\nassert m.data(m.index(0,0),D)=='1.000'\nh=[];m.dataChanged.connect(lambda *a:h.append(1));r=[];m.rowsInserted.connect(lambda *a:r.append(1))\nassert m.setData(m.index(0,1),'3.5',E) and m.data(m.index(0,1),D)=='3.500' and h==[1]\nassert not m.setData(m.index(0,1),'abc',E) and h==[1]\nassert m.flags(m.index(0,0)) & Qt.ItemFlag.ItemIsEditable\nm.add_point(5,6);assert m.rowCount()==2 and r==[1] and m.data(m.index(1,1),D)=='6.000'", qt=True),
        code("qt_debounce", "With PySide6, write class Debouncer(QObject) with a signal fired = Signal(str), constructor Debouncer(ms, parent=None) and method push(text): `fired` is emitted once, with the last text pushed, when ms milliseconds pass without another push.",
             "from PySide6.QtCore import QCoreApplication,QTimer\napp=QCoreApplication([])\nd=Debouncer(40);g=[];d.fired.connect(g.append)\nfor i,t in enumerate('abc'): QTimer.singleShot(i*10,lambda t=t:d.push(t))\nQTimer.singleShot(45,lambda:g.append('early') if g else None)\nQTimer.singleShot(200,app.quit);app.exec();assert g==['c'],g", qt=True),
        code("db_window", "This function should return the maximum of every window of length k in O(n), but it fails some tests. Fix it, keeping its name and signature.\n```python\nfrom collections import deque\ndef window_max(a, k):\n    q, out = deque(), []\n    for i, x in enumerate(a):\n        while q and a[q[-1]] > x: q.pop()\n        q.append(i)\n        if q[0] < i - k: q.popleft()\n        if i >= k: out.append(a[q[0]])\n    return out\n```",
             "import random\nfor _ in range(200):\n    a=[random.randint(-9,9) for _ in range(random.randint(1,12))];k=random.randint(1,len(a))\n    assert window_max(a,k)==[max(a[i:i+k]) for i in range(len(a)-k+1)]"),
        code("db_defaults", "Two callers of this code see each other's data and the total is sometimes wrong. Fix every bug, keeping names and signatures.\n```python\nclass Basket:\n    items = []\n    def __init__(self, prices={}): self.prices = prices\n    def set_price(self, name, p): self.prices[name] = p\n    def add(self, name, qty=1): self.items.append((name, qty))\n    def total(self): return sum(self.prices[n] for n, q in self.items)\n```",
             "a,b=Basket(),Basket();a.set_price('x',2.5);a.add('x',4);assert a.total()==10 and b.items==[] and b.prices=={}\np={'y':1};c=Basket(p);c.set_price('z',9);assert p=={'y':1}\nc.add('y');c.add('z',2);assert c.total()==19 and a.total()==10"),
        code("fit_nonlinear", "Write fit(t, y) that fits y = A exp(-k t) + C by non-linear least squares using numpy only (no scipy) and returns (A, k, C) as floats. It must converge from the data alone for k between 0.05 and 5 with t starting at 0 and small noise.",
             "import numpy as np\nr=np.random.default_rng(3)\nfor A,k,C in ((5,.7,1),(2,.08,-1),(-3,3,4),(10,1.5,0)):\n    t=np.linspace(0,4/k,40);y=A*np.exp(-k*t)+C+r.normal(0,.002,40);p=fit(t,y)\n    assert np.allclose(p,(A,k,C),rtol=.02,atol=.02),(p,(A,k,C))"),
        code("la_solve", "Write solve(A, b) in pure Python (no numpy) with Gaussian elimination and partial pivoting; A is a list of rows and must not be modified. Raise ValueError if A is singular to 1e-12.",
             "A=[[0,2,1],[1,-2,-3],[-1,1,2]];B=[r[:] for r in A];x=solve(A,[-8,0,3]);assert A==B and all(abs(p-q)<1e-9 for p,q in zip(x,[-4,-5,2]))\nx=solve([[1e-20,1],[1,1]],[1,2]);assert abs(x[0]-1)<1e-9 and abs(x[1]-1)<1e-9\ntry: solve([[1,2],[2,4]],[1,2]); assert 0\nexcept ValueError: pass"),
        num("cc_trace", "What does this program print?\n```python\n" + LONG + "\n```", long_answer(), rel=0)]


def words(t): return re.findall(r"[^\W\d_]+", t)
def is_json(t, f):
    try: return bool(f(json.loads(t.strip())))
    except Exception: return False


def instructions():
    return [
        rule("if_bullets", "Write exactly four bullet points about photosynthesis. Each line starts with '- ' and has at most 9 words. Nothing before or after them.", lambda t: (lambda L: len(L) == 4 and all(x.startswith("- ") and len(x[2:].split()) <= 9 for x in L))(t.strip().split("\n"))),
        rule("if_noletter", "Write one sentence of 8 to 14 words in English about the sea without using the letter 'a' anywhere. Output only the sentence.", lambda t: "a" not in t.lower() and 8 <= len(words(t)) <= 14),
        rule("if_json", "Output only a JSON object, with no code fence: keys \"primes\" (the first six primes above 50, ascending), \"sum\" (their sum) and \"even_count\" (how many are even).", lambda t: is_json(t, lambda d: d == {"primes": [53, 59, 61, 67, 71, 73], "sum": 384, "even_count": 0})),
        rule("if_spanish", "Responde en español con exactamente tres líneas numeradas '1.', '2.' y '3.', cada una terminada en punto y coma, con los pasos para calibrar un pHmetro. No añadas nada más.", lambda t: (lambda L: len(L) == 3 and all(x.startswith(f"{i}.") and x.rstrip().endswith(";") for i, x in enumerate(L, 1)))(t.strip().split("\n"))),
        rule("if_correct", "A colleague writes: 'The pH of 1e-8 M HCl is 8, because pH = -log10(1e-8).' Reply with only one word, CORRECT or WRONG, then a comma and the right pH with two decimals.", lambda t: bool(re.fullmatch(r"\**WRONG\**\s*,\s*\**6\.9[78]\**\.?", t.strip())))]


TOOLS = [Q._fn("list_files", "List the files of the project.", {}, []), Q._fn("read_file", "Read a file.", {"path": {"type": "string"}}, ["path"]),
         Q._fn("replace_in_file", "Replace an exact text, which must occur once, in a file.", {"path": {"type": "string"}, "old": {"type": "string"}, "new": {"type": "string"}}, ["path", "old", "new"]), Q._fn("run_tests", "Run the tests and return their output.", {}, [])]
REPOS = {"ag_fix": ("The tests of this project fail. Find the cause, fix the code (not the tests) and check it. Say DONE when the tests pass.",
    {"stats.py": "def median(x):\n    x = sorted(x)\n    n = len(x)\n    return x[n // 2]\n\ndef spread(x):\n    return max(x) - min(x)\n", "report.py": "from stats import median, spread\n\ndef line(name, x):\n    return f'{name}: {median(x):.1f} +- {spread(x) / 2:.1f}'\n",
     "test_all.py": "from stats import median\nfrom report import line\nassert median([3, 1, 2]) == 2\nassert median([4, 1, 3, 2]) == 2.5\nassert line('a', [1, 2]) == 'a: 1.5 +- 0.5'\nprint('ALL PASSED')\n"}),
  "ag_feature": ("Add a function convert(value, src, dst) to units.py that converts between any two units of the same kind and raises ValueError for units of different kinds or unknown ones, so that the tests pass. Do not change the tests. Say DONE when they pass.",
    {"units.py": "LENGTH = {'m': 1.0, 'cm': 0.01, 'in': 0.0254}\nMASS = {'kg': 1.0, 'g': 0.001, 'lb': 0.45359237}\n# temperature: C, K, F\n", "test_all.py": "from units import convert\nassert abs(convert(1, 'in', 'cm') - 2.54) < 1e-9\nassert abs(convert(2, 'lb', 'g') - 907.18474) < 1e-6\nassert abs(convert(100, 'C', 'F') - 212) < 1e-9\nassert abs(convert(0, 'K', 'C') + 273.15) < 1e-9\nfor a in ((1, 'm', 'kg'), (1, 'C', 'm'), (1, 'x', 'm')):\n    try: convert(*a)\n    except ValueError: pass\n    else: raise AssertionError(a)\nprint('ALL PASSED')\n"})}


def run_repo(files):
    with tempfile.TemporaryDirectory(prefix="bridge-q-") as d:
        for k, v in files.items(): Path(d, k).write_text(v)
        try: p = subprocess.run([sys.executable, "test_all.py"], cwd=d, capture_output=True, text=True, timeout=10, env={"PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1"}, preexec_fn=Q._limits); return (p.stdout + p.stderr)[-1500:]
        except subprocess.TimeoutExpired: return "timeout"


SHIM = "import os, sys, types\nos.environ['QT_QPA_PLATFORM'] = 'offscreen'\ntry: import PySide6\nexcept ImportError:\n    import PyQt6.QtCore as C, PyQt6.QtGui as G, PyQt6.QtWidgets as W\n    C.Signal, C.Slot, C.Property = C.pyqtSignal, C.pyqtSlot, C.pyqtProperty; P = types.ModuleType('PySide6'); P.QtCore, P.QtGui, P.QtWidgets = C, G, W\n    sys.modules.update({'PySide6': P, 'PySide6.QtCore': C, 'PySide6.QtGui': G, 'PySide6.QtWidgets': W})\n"


def check(it, text):
    if it["kind"] == "num":
        m = re.findall(r"ANSWER\W*?(-?\d[\d,]*(?:\.\d+)?(?:\s*(?:[eE]|(?:\\times|×|x|\*)\s*10\s*\^?\s*\{?)\s*[-+−⁻]?\s*[\d⁰¹²³⁴-⁹]+)?)", (text or "").replace("−", "-").replace("**", "").replace("$", "").replace("\\,", ""))
        if not m: return False, "no ANSWER line"
        s = re.sub(r"\s*(?:\\times|×|x|\*)\s*10\s*\^?\s*\{?\s*", "e", m[-1]).replace(",", "").replace(" ", "").translate(str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻", "0123456789-"))
        try: v = float(s)
        except ValueError: return False, f"unreadable {m[-1]!r}"
        ok = abs(v - it["answer"]) <= max(it["tol"], it["rel"] * abs(it["answer"]), 1e-9); return ok, f"{v:g}" + ("" if ok else f", expected {it['answer']:.6g}")
    if it["kind"] == "rule": ok = it["f"](text or ""); return ok, "" if ok else (text or "")[:160]
    c = Q.extract_code(text)
    if c is None: return False, "no code"
    with tempfile.TemporaryDirectory(prefix="bridge-q-") as d:
        p = os.path.join(d, "case.py"); Path(p).write_text((SHIM if it["qt"] else "") + c + "\n\n" + it["tests"] + "\nprint('TESTS PASSED')\n")
        lim = (lambda: None) if it["qt"] or "numpy" in it["tests"] else Q._limits
        try: r = subprocess.run([sys.executable, "-I", p], cwd=d, capture_output=True, text=True, timeout=20, env={"PATH": "/usr/bin:/bin", "HOME": d, "OPENBLAS_NUM_THREADS": "2"}, preexec_fn=lim)
        except subprocess.TimeoutExpired: return False, "timeout"
    ok = "TESTS PASSED" in r.stdout; return ok, "" if ok else (r.stderr.strip().split("\n") or ["?"])[-1][:200]


def post(port, body):
    r = urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"}); return json.load(urllib.request.urlopen(r, timeout=1800))


def agent(ask, prompt, files):
    files = dict(files); tests = files["test_all.py"]; m = [{"role": "system", "content": "You are a coding agent. Work only through the tools."}, {"role": "user", "content": prompt}]; bad = calls = made = 0
    for _ in range(14):
        d = ask(m, TOOLS); x = d["choices"][0]["message"]; made += d["usage"]["completion_tokens"]; tc = x.get("tool_calls") or []
        m.append({k: x[k] for k in ("role", "content", "reasoning_content", "tool_calls") if x.get(k)} | {"role": "assistant"})
        if not tc: break
        for c in tc:
            calls += 1; f = c["function"]
            try: a = json.loads(f["arguments"] or "{}")
            except ValueError: a = None
            p = (a or {}).get("path", "")
            if a is None: r = "error: the arguments are not JSON"; bad += 1
            elif f["name"] == "list_files": r = "\n".join(files)
            elif f["name"] == "run_tests": r = run_repo(files)
            elif p not in files: r = "error: no such file"; bad += 1
            elif f["name"] == "read_file": r = files[p]
            elif f["name"] == "replace_in_file" and files[p].count(a.get("old", "")) == 1 and a.get("old"): files[p] = files[p].replace(a["old"], a.get("new", "")); r = "ok"
            else: r = "error: the text must occur exactly once"; bad += 1
            m.append({"role": "tool", "tool_call_id": c["id"], "content": r})
    ok = files["test_all.py"] == tests and "ALL PASSED" in run_repo(files); return ok, f"{calls} calls, {bad} rejected", made


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--port", type=int, default=8095); ap.add_argument("--out"); ap.add_argument("--effort", default="high"); ap.add_argument("--seed", type=int, default=1); ap.add_argument("--temperature", type=float, default=0.0); ap.add_argument("--max-tokens", type=int, default=10000); ap.add_argument("--only", default=""); a = ap.parse_args()
    model = json.load(urllib.request.urlopen(f"http://127.0.0.1:{a.port}/v1/models"))["data"][0]["id"]; out = {"when": time.strftime("%F %T"), **{k: getattr(a, k) for k in ("effort", "seed", "temperature", "max_tokens")}, "items": {}}
    def ask(m, tools=None): return post(a.port, {"model": model, "messages": m, "temperature": a.temperature, "seed": a.seed, "max_tokens": a.max_tokens, "reasoning_effort": a.effort, **({"tools": tools} if tools else {})})
    for it in science() + programs() + instructions() + [{"label": k, "kind": "agent"} for k in REPOS]:
        if not it["label"].startswith(a.only): continue
        t = time.time()
        try:
            if it["kind"] == "agent": ok, why, n = agent(ask, *REPOS[it["label"]])
            else:
                d = ask(it["messages"]); c = d["choices"][0]; n = d["usage"]["completion_tokens"]; ok, why = check(it, c["message"].get("content"))
                if c.get("finish_reason") == "length": why = "cut at max_tokens; " + why
        except Exception as e: ok, why, n = False, f"{type(e).__name__}: {e}"[:200], 0
        out["items"][it["label"]] = {"ok": ok, "why": why, "tokens": n, "s": round(time.time() - t, 1)}; print("ok  " if ok else "FAIL", f"{it['label']:16} {n:6} tok {time.time() - t:6.1f} s  {why}", flush=True)
        k = {}; [k.setdefault(x.split("_")[0], []).append(v["ok"]) for x, v in out["items"].items()]; out["score"] = {x: f"{sum(v)}/{len(v)}" for x, v in k.items()}; out["total"] = f"{sum(v['ok'] for v in out['items'].values())}/{len(out['items'])}"
        if a.out: Path(a.out).write_text(json.dumps(out, indent=1))
    print(json.dumps({"score": out["score"], "total": out["total"]}))


if __name__ == "__main__": main()
