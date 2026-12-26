#!/usr/bin/env python3
"""Verifiable-answer suite for equivalence checks between engine configurations (e.g. K46 split vs HSD helper cache).

Every item has one correct answer that a checker verifies without a model: exact arithmetic, known science values
(with a stated tolerance), Python functions run against unit tests, logic puzzles, and retrieval of two numbers
hidden in a long prompt (so the prefill path of each configuration is exercised, not only decode).

Pure module: no engine, no network.  run_side_requests.py --suite quality sends the items; score_quality.py scores
saved results.  Model-written code runs in a separate `python3 -I` process in an empty temp dir with CPU, memory and
file-size limits and a timeout.
"""
from __future__ import annotations
import json
import math
import os
import re
import resource
import subprocess
import sys
import tempfile

CHARS_PER_TOKEN = 1.89   # same filler measure as run_side_requests.py

NUMBER_ONLY = ' Reply with only the final number, no words.'
SYS_PLAIN = 'You are a precise assistant.'
SYS_CODE = 'You are a careful Python programmer. Reply with one ```python code block and nothing else.'


# ------------------------------------------------------------------------------------------------------- items
def _num(label, prompt, answer, tol=0.0, rel=0.0, think=False, max_tokens=64):
    return {'label': label, 'kind': 'number', 'think': think, 'max_tokens': max_tokens,
            'messages': [{'role': 'system', 'content': SYS_PLAIN}, {'role': 'user', 'content': prompt + NUMBER_ONLY}],
            'answer': answer, 'tol': tol, 'rel': rel}


def _code(label, prompt, tests, max_tokens=512):
    return {'label': label, 'kind': 'code', 'think': False, 'max_tokens': max_tokens,
            'messages': [{'role': 'system', 'content': SYS_CODE}, {'role': 'user', 'content': prompt}], 'tests': tests}


ARITH = [
    _num('ar_mul', 'Compute 4837 * 2963.', 4837 * 2963),
    _num('ar_div', 'Compute 987654 integer-divided by 37 (floor division).', 987654 // 37),
    _num('ar_mod', 'Compute 7^23 mod 101.', pow(7, 23, 101)),
    _num('ar_sum', 'Compute 1234 + 5678 - 910 + 1112 - 1314.', 1234 + 5678 - 910 + 1112 - 1314),
    _num('ar_frac', 'Compute 3/8 + 5/12 as a decimal with four digits after the point.', 3 / 8 + 5 / 12, tol=5e-5),
    _num('ar_pow', 'Compute 2^40.', 2 ** 40),
    _num('ar_sqrt', 'Compute the square root of 1522756.', 1234),
    _num('ar_series', 'Compute the sum of the integers from 1 to 2500.', 2500 * 2501 // 2),
]

SCIENCE = [
    _num('sci_molar', 'What is the molar mass of sulfuric acid H2SO4 in g/mol, using H=1.008, S=32.06, O=16.00? '
         'Give two decimals.', 2 * 1.008 + 32.06 + 4 * 16.00, tol=0.011),
    _num('sci_ke', 'A 1500 kg car moves at 20 m/s. What is its kinetic energy in joules?', 0.5 * 1500 * 20 ** 2),
    _num('sci_gas', 'Using PV = nRT with R = 8.314 J/(mol K), what pressure in pascals do 2 mol of ideal gas exert '
         'in 0.05 m^3 at 300 K? Round to the nearest pascal.', 2 * 8.314 * 300 / 0.05, tol=1.0),
    _num('sci_ohm', 'A 12 V source drives current through a 4 ohm and a 2 ohm resistor in series. What is the current '
         'in amperes?', 2.0, tol=1e-6),
    _num('sci_freefall', 'An object falls from rest for 3 s with g = 9.81 m/s^2 and no air resistance. How many '
         'meters does it fall? Give two decimals.', 0.5 * 9.81 * 9, tol=0.006),
    _num('sci_light', 'Light travels at 299792458 m/s. How many meters does it travel in 0.002 s?', 299792458 * 0.002),
    _num('sci_halflife', 'A sample of 800 g has a half-life of 5 years. How many grams remain after 15 years?', 100.0),
    _num('sci_celsius', 'Convert 98.6 degrees Fahrenheit to Celsius. Give one decimal.', 37.0, tol=0.051),
]

CODE = [
    _code('code_prime', 'Write a function is_prime(n) that returns True if the integer n is prime and False otherwise.',
          'assert [n for n in range(-3, 40) if is_prime(n)] == [2,3,5,7,11,13,17,19,23,29,31,37]\n'
          'assert is_prime(7919) and not is_prime(7917)'),
    _code('code_rle', 'Write a function rle(s) that run-length encodes a string: "aaabcc" -> "a3b1c2". Empty string -> "".',
          'assert rle("aaabcc") == "a3b1c2"\nassert rle("") == ""\nassert rle("z") == "z1"\nassert rle("aabbaa") == "a2b2a2"'),
    _code('code_roman', 'Write a function to_roman(n) that converts an integer 1..3999 to a Roman numeral string.',
          'assert to_roman(1994) == "MCMXCIV"\nassert to_roman(3999) == "MMMCMXCIX"\nassert to_roman(4) == "IV"\n'
          'assert to_roman(58) == "LVIII"'),
    _code('code_paren', 'Write a function balanced(s) that returns True if the brackets ()[]{} in s are balanced. '
          'Other characters are ignored.',
          'assert balanced("a(b[c]{d})") and balanced("")\nassert not balanced("(]") and not balanced("((")\n'
          'assert not balanced("}{")'),
    _code('code_flatten', 'Write a function flatten(x) that flattens arbitrarily nested lists into one list, keeping order.',
          'assert flatten([1,[2,[3,[4]],5],[]]) == [1,2,3,4,5]\nassert flatten([]) == []'),
    _code('code_topk', 'Write a function top_words(text, k) that returns the k most frequent lowercase words '
          '(split on whitespace, lowercased) as a list, ties broken alphabetically.',
          'assert top_words("b a B c a b", 2) == ["b", "a"]\nassert top_words("x y z", 2) == ["x", "y"]'),
    _code('code_merge', 'Write a function merge_intervals(iv) that merges overlapping closed intervals given as a list of '
          '[start, end] pairs and returns them sorted.',
          'assert merge_intervals([[1,3],[2,6],[8,10],[15,18]]) == [[1,6],[8,10],[15,18]]\n'
          'assert merge_intervals([[1,4],[4,5]]) == [[1,5]]\nassert merge_intervals([]) == []'),
    _code('code_binsearch', 'Write a function lower_bound(a, x) that returns the first index i in the sorted list a '
          'with a[i] >= x (len(a) if none), using binary search.',
          'assert lower_bound([1,2,2,4], 2) == 1\nassert lower_bound([1,2,2,4], 5) == 4\nassert lower_bound([], 1) == 0\n'
          'assert lower_bound([1,3], 0) == 0'),
]

REASON = [   # thinking on: these need a few steps; the check reads the final answer only
    _num('rs_divisible', 'How many integers from 1 to 1000 inclusive are divisible by 3 or by 5?', 467, think=True,
         max_tokens=3072),
    _num('rs_zeros', 'How many trailing zeros does 100 factorial have?', 24, think=True, max_tokens=3072),
    _num('rs_digits', 'What is the sum of the decimal digits of 2^20?', 31, think=True, max_tokens=3072),
    _num('rs_trains', 'Two trains 300 km apart move toward each other at 70 km/h and 80 km/h. After how many hours '
         'do they meet?', 2.0, tol=1e-6, think=True, max_tokens=3072),
    _num('rs_handshakes', 'At a party each of 23 people shakes hands with every other person exactly once. How many '
         'handshakes are there?', 253, think=True, max_tokens=3072),
]


def _haystack(index: int, approx_tokens: int, needles: list[tuple[float, str]]) -> str:
    """Deterministic distractor text with `needles` inserted at relative positions (0..1)."""
    lines, n, chars = [], 0, int(approx_tokens * CHARS_PER_TOKEN)
    while sum(len(x) + 1 for x in lines) < chars:
        k = index * 7919 + n
        lines.append(f'Record {n}: sensor {k % 53} reported {k % 997} units at depth {k % 211} m; status nominal.')
        n += 1
    for pos, text in sorted(needles, reverse=True):
        lines.insert(int(pos * len(lines)), text)
    return '\n'.join(lines)


def long_items(sizes: tuple[int, ...] = (4096, 16384, 30720)) -> list[dict]:
    out = []
    for i, size in enumerate(sizes):
        a, b = 1000 + 37 * (i + 3) ** 3, 2000 + 53 * (i + 5) ** 2
        text = _haystack(i, size, [(0.17, f'NOTE: the access code for vault Amber is {a}.'),
                                   (0.83, f'NOTE: the access code for vault Cobalt is {b}.')])
        out.append({'label': f'long_{size // 1024}k', 'kind': 'number', 'think': False, 'max_tokens': 48,
                    'messages': [{'role': 'system', 'content': SYS_PLAIN},
                                 {'role': 'user', 'content': text + '\n\nWhat is the access code for vault Amber plus '
                                  'the access code for vault Cobalt?' + NUMBER_ONLY}],
                    'answer': a + b, 'tol': 0.0, 'rel': 0.0})
    return out


def items(long_sizes: tuple[int, ...] = (4096, 16384, 30720)) -> list[dict]:
    return ARITH + SCIENCE + CODE + REASON + long_items(long_sizes)



VAULTS = ('Amber', 'Basalt', 'Cobalt', 'Dune', 'Ember', 'Fjord', 'Garnet', 'Harbor')


def retrieval_items(sizes: tuple[int, ...] = (196608,)) -> list[dict]:
    """Per size, ONE haystack with eight coded needles spread from 6 % to 94 % of the text and eight questions that
    share it as a prefix (only the first read is full; the others reuse the history): four single lookups and four
    sums of two needles far apart.  The values are distinct per size so a cached answer cannot pass."""
    out = []
    for i, size in enumerate(sizes):
        codes = [1000 + (7919 * (i + 1) * (k + 3) ** 2 + 104729 * k * k * k) % 8999 for k in range(len(VAULTS))]
        pos = [0.06 + 0.88 * k / (len(VAULTS) - 1) for k in range(len(VAULTS))]
        text = _haystack(100 + i, size, [(p, f'NOTE: the access code for vault {v} is {c}.')
                                         for p, v, c in zip(pos, VAULTS, codes)])
        qs = [(f'What is the access code for vault {VAULTS[k]}?', codes[k]) for k in (0, 3, 5, 7)]
        qs += [(f'What is the access code for vault {VAULTS[a]} plus the access code for vault {VAULTS[b]}?',
                codes[a] + codes[b]) for a, b in ((0, 7), (1, 6), (2, 5), (3, 4))]
        for j, (q, ans) in enumerate(qs):
            out.append({'label': f'ret_{size // 1024}k_{j}', 'kind': 'number', 'think': False, 'max_tokens': 48,
                        'messages': [{'role': 'system', 'content': SYS_PLAIN},
                                     {'role': 'user', 'content': text + '\n\n' + q + NUMBER_ONLY}],
                        'answer': ans, 'tol': 0.0, 'rel': 0.0})
    return out

# ------------------------------------------------------------------------------------- agent suite (tools, JSON)
def _fn(name, desc, props, req):
    return {'type': 'function', 'function': {'name': name, 'description': desc,
            'parameters': {'type': 'object', 'properties': props, 'required': req}}}


WEATHER = _fn('get_weather', 'Current weather for a city.',
              {'city': {'type': 'string'}, 'unit': {'type': 'string', 'enum': ['celsius', 'fahrenheit']}}, ['city', 'unit'])
CALC = _fn('calculator', 'Evaluate an arithmetic expression exactly.', {'expression': {'type': 'string'}}, ['expression'])
SEARCH = _fn('search_web', 'Search the web.', {'query': {'type': 'string'}}, ['query'])
FILE = _fn('read_file', 'Read a text file from the project.', {'path': {'type': 'string'}}, ['path'])
SYS_AGENT = 'You are a helpful assistant. Use a tool when it is needed.'


def _tool(label, prompt, tools, name, args, think=False):
    """`args`: {key: expected} - a string expected value must appear in the argument (case-insensitive), a number
    must equal it after evaluating an arithmetic expression argument."""
    return {'label': label, 'kind': 'tool', 'think': think, 'max_tokens': 1024 if think else 256, 'tools': tools,
            'messages': [{'role': 'system', 'content': SYS_AGENT}, {'role': 'user', 'content': prompt}],
            'tool_name': name, 'tool_args': args}


def _json(label, prompt, expect, schema=None):
    it = {'label': label, 'kind': 'json', 'think': False, 'max_tokens': 256, 'expect': expect,
          'messages': [{'role': 'system', 'content': 'Reply with JSON only, no prose.'}, {'role': 'user', 'content': prompt}]}
    if schema is not None:
        it['response_format'] = {'type': 'json_schema', 'json_schema': {'name': label, 'schema': schema, 'strict': True}}
    else:
        it['response_format'] = {'type': 'json_object'}
    return it


def agent_items() -> list[dict]:
    followup = [{'role': 'system', 'content': SYS_AGENT},
                {'role': 'user', 'content': 'What is the weather in Oslo right now, in celsius?'},
                {'role': 'assistant', 'content': '', 'tool_calls': [{'id': 'call_1', 'type': 'function', 'function': {
                    'name': 'get_weather', 'arguments': json.dumps({'city': 'Oslo', 'unit': 'celsius'})}}]},
                {'role': 'tool', 'tool_call_id': 'call_1', 'content': json.dumps({'city': 'Oslo', 'temp_c': -7, 'sky': 'snow'})},
                {'role': 'user', 'content': 'How many degrees below zero is it there? Answer with the number only.'}]
    return [
        _tool('tool_weather', 'What is the weather in Lima right now? I want it in celsius.', [WEATHER, SEARCH],
              'get_weather', {'city': 'lima', 'unit': 'celsius'}),
        _tool('tool_calc', 'Use the calculator to compute 17 * 23 + 5 exactly.', [CALC, SEARCH], 'calculator',
              {'expression': 396}),
        _tool('tool_pick', 'Open the file src/main.py and tell me what it does.', [SEARCH, FILE, CALC], 'read_file',
              {'path': 'src/main.py'}),
        _tool('tool_think', 'I need the exact value of 2**20 - 12345. Use the right tool.', [SEARCH, CALC], 'calculator',
              {'expression': 1036231}, think=True),
        {'label': 'tool_result', 'kind': 'number', 'think': False, 'max_tokens': 48, 'tools': [WEATHER],
         'messages': followup, 'answer': 7, 'tol': 0.0, 'rel': 0.0},
        _json('json_object', 'Ana Ruiz is 31 years old and lives in Quito. Give an object with keys name, age, city.',
              {'name': 'Ana Ruiz', 'age': 31, 'city': 'Quito'}),
        _json('json_primes', 'Give an object with key "primes": the list of all prime numbers below 30, ascending.',
              {'primes': [2, 3, 5, 7, 11, 13, 17, 19, 23, 29]}),
        _json('json_schema', 'The order: 3 notebooks at 2.5 each and 2 pens at 1.25 each. Give the line items and the total.',
              {'total': 10.0},
              schema={'type': 'object', 'properties': {
                  'items': {'type': 'array', 'items': {'type': 'object', 'properties': {
                      'name': {'type': 'string'}, 'qty': {'type': 'integer'}, 'price': {'type': 'number'}},
                      'required': ['name', 'qty', 'price']}},
                  'total': {'type': 'number'}}, 'required': ['items', 'total']}),
    ]


def _safe_eval(expr: str) -> float | None:
    import ast
    import operator as op
    ops = {ast.Add: op.add, ast.Sub: op.sub, ast.Mult: op.mul, ast.Div: op.truediv, ast.Pow: op.pow, ast.USub: op.neg,
           ast.UAdd: op.pos, ast.Mod: op.mod, ast.FloorDiv: op.floordiv}

    def ev(n):
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in ops:
            if isinstance(n.op, ast.Pow) and abs(ev(n.right)) > 64:
                raise ValueError('exponent')
            return ops[type(n.op)](ev(n.left), ev(n.right))
        if isinstance(n, ast.UnaryOp) and type(n.op) in ops:
            return ops[type(n.op)](ev(n.operand))
        raise ValueError('not arithmetic')
    try:
        return float(ev(ast.parse(expr.replace('^', '**').replace('×', '*'), mode='eval').body))
    except (ValueError, SyntaxError, ZeroDivisionError, TypeError, OverflowError):
        return None


def check_tool(item: dict, message: dict) -> dict:
    calls = (message or {}).get('tool_calls') or []
    if not calls:
        return {'ok': False, 'why': 'no tool call'}
    fn = calls[0].get('function') or {}
    if fn.get('name') != item['tool_name']:
        return {'ok': False, 'why': f"called {fn.get('name')}"}
    try:
        args = json.loads(fn.get('arguments') or '{}')
    except ValueError:
        return {'ok': False, 'why': 'arguments are not JSON'}
    for k, want in item['tool_args'].items():
        got = args.get(k)
        if isinstance(want, (int, float)):
            v = _safe_eval(str(got)) if got is not None else None
            if v is None or abs(v - want) > 1e-9:
                return {'ok': False, 'why': f'{k}={got!r}'}
        elif got is None or str(want).lower() not in str(got).lower():
            return {'ok': False, 'why': f'{k}={got!r}'}
    return {'ok': True, 'why': '', 'got': args}


def _subset(want, got) -> bool:
    if isinstance(want, dict):
        return isinstance(got, dict) and all(k in got and _subset(v, got[k]) for k, v in want.items())
    if isinstance(want, list):
        return isinstance(got, list) and len(want) == len(got) and all(_subset(a, b) for a, b in zip(want, got))
    if isinstance(want, (int, float)) and not isinstance(want, bool):
        return isinstance(got, (int, float)) and abs(got - want) <= 1e-6 * max(1, abs(want))
    return isinstance(got, str) and str(want).strip().lower() == got.strip().lower()


def check_json(item: dict, content: str) -> dict:
    text = (content or '').strip()
    m = re.search(r'```(?:json)?\s*\n(.*?)```', text, re.S)
    if m:
        text = m.group(1).strip()
    try:
        got = json.loads(text)
    except ValueError:
        return {'ok': False, 'why': 'not JSON'}
    ok = _subset(item['expect'], got)
    return {'ok': ok, 'why': '' if ok else 'values differ', 'got': got}


def request_body(item: dict, model: str) -> dict:
    body = {'model': model, 'messages': item['messages'], 'temperature': 0, 'stream': False,
            'max_tokens': item['max_tokens']}
    if not item['think']:
        body['chat_template_kwargs'] = {'enable_thinking': False}
    for k in ('tools', 'response_format'):
        if k in item:
            body[k] = item[k]
    return body


# ----------------------------------------------------------------------------------------------------- checks
_NUM = re.compile(r'-?\d[\d,]*(?:\.\d+)?(?:[eE][-+]?\d+)?')


def final_number(text: str) -> float | None:
    """The last number in the answer (thousands separators allowed); None if there is none."""
    if not text:
        return None
    text = re.sub(r'\\boxed\{([^}]*)\}', r' \1 ', text)
    found = _NUM.findall(text.replace('\u2212', '-'))
    if not found:
        return None
    try:
        return float(found[-1].replace(',', ''))
    except ValueError:
        return None


def check_number(item: dict, content: str) -> dict:
    got = final_number(content)
    if got is None:
        return {'ok': False, 'why': 'no number', 'got': None}
    ans = float(item['answer'])
    tol = max(item.get('tol', 0.0), item.get('rel', 0.0) * abs(ans), 1e-9 * max(1.0, abs(ans)))
    ok = abs(got - ans) <= tol
    return {'ok': ok, 'why': '' if ok else f'expected {ans}', 'got': got}


def extract_code(content: str) -> str | None:
    blocks = re.findall(r'```(?:python|py)?\s*\n(.*?)```', content or '', re.S)
    if blocks:
        return max(blocks, key=len)
    return content if content and 'def ' in content else None


def _limits():
    resource.setrlimit(resource.RLIMIT_CPU, (5, 5))
    resource.setrlimit(resource.RLIMIT_AS, (512 << 20, 512 << 20))
    resource.setrlimit(resource.RLIMIT_FSIZE, (1 << 20, 1 << 20))
    os.setsid()


def check_code(item: dict, content: str) -> dict:
    code = extract_code(content)
    if code is None:
        return {'ok': False, 'why': 'no code block'}
    with tempfile.TemporaryDirectory(prefix='strata-quality-') as d:
        path = os.path.join(d, 'case.py')
        with open(path, 'w') as f:
            f.write(code + '\n\n' + item['tests'] + '\nprint("TESTS PASSED")\n')
        try:
            p = subprocess.run([sys.executable, '-I', path], cwd=d, capture_output=True, text=True, timeout=10,
                               env={'PATH': '/usr/bin:/bin'}, preexec_fn=_limits)
        except subprocess.TimeoutExpired:
            return {'ok': False, 'why': 'timeout'}
    ok = p.returncode == 0 and 'TESTS PASSED' in p.stdout
    return {'ok': ok, 'why': '' if ok else (p.stderr.strip().splitlines() or ['exit %d' % p.returncode])[-1][:200]}


def check(item: dict, content: str, finish_reason: str | None = None, message: dict | None = None) -> dict:
    if item['kind'] == 'tool':
        out = check_tool(item, message or {})
    elif item['kind'] == 'json':
        out = check_json(item, content)
    else:
        out = check_code(item, content) if item['kind'] == 'code' else check_number(item, content)
    if not out['ok'] and finish_reason == 'length' and not (content or '').strip():
        out['why'] = 'truncated before an answer'
        out['truncated'] = True
    return out


if __name__ == '__main__':   # print the suite (labels, kinds, sizes) without running anything
    for it in items():
        print(f"{it['label']:16} {it['kind']:6} think={it['think']!s:5} max={it['max_tokens']:5} "
              f"chars={sum(len(m['content']) for m in it['messages'])}")
    print(math.fsum(1 for _ in items()), 'items')
