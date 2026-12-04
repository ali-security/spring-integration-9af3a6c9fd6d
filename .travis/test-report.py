#!/usr/bin/env python3
"""Seal build: summarize a module's JUnit XML results.

Prints every skipped test with the reason taken from its source annotation
(@Ignore/@Disabled message, or the surrounding guard), then the totals last so
they are the final lines of the CI log.
"""
import glob
import os
import re
import sys
import xml.etree.ElementTree as ET

module = sys.argv[1]
results = sorted(glob.glob(os.path.join(module, 'build', 'test-results', 'test', '*.xml')))
src_root = os.path.join(module, 'src', 'test')

ANN = re.compile(r'@(Ignore|Disabled|LongRunningTest|EnabledIf|DisabledIf|EnabledOn\w*|DisabledOn\w*)\b\s*(\(([^()]*|\([^()]*\))*\))?')
src_cache = {}


def source_for(classname):
    outer = classname.split('$')[0]
    rel = outer.replace('.', os.sep)
    for ext in ('.java', '.kt'):
        for base in ('java', 'kotlin'):
            path = os.path.join(src_root, base, rel + ext)
            if os.path.exists(path):
                if path not in src_cache:
                    with open(path, encoding='utf-8', errors='replace') as f:
                        src_cache[path] = f.read()
                return src_cache[path]
    return None


def describe(ann_text):
    m = re.search(r'"([^"]*)"', ann_text)
    name = ann_text.split('(')[0].strip().lstrip('@')
    if name == 'LongRunningTest':
        return 'long-running test guard (@LongRunningTest, RUN_LONG_INTEGRATION_TESTS)'
    if m and m.group(1):
        return '@%s: %s' % (name, m.group(1))
    return '@%s in upstream source (upstream gave no message)' % name


def reason(classname, method):
    src = source_for(classname)
    if src is None:
        return 'source not found'
    method_name = re.sub(r'[\[(].*$', '', method).strip()
    idx = None
    for m in re.finditer(r'\b(void|fun)\s+`?' + re.escape(method_name) + r'`?\s*\(', src):
        idx = m.start()
    if idx is not None:
        head = src[max(0, idx - 600):idx]
        # only annotations after the previous member's closing brace / semicolon
        cut = max(head.rfind('}'), head.rfind(';'))
        anns = list(ANN.finditer(head[cut + 1:]))
        if anns:
            return describe(anns[-1].group(0))
    cls_simple = classname.split('.')[-1].split('$')[-1]
    cm = re.search(r'\b(class|interface)\s+' + re.escape(cls_simple) + r'\b', src)
    if cm:
        head = src[:cm.start()]
        cut = max(head.rfind('}'), head.rfind(';'))
        anns = list(ANN.finditer(head[cut + 1:]))
        if anns:
            return describe(anns[-1].group(0))
    if 'LongRunningIntegrationTest' in src:
        return 'long-running test guard (LongRunningIntegrationTest rule)'
    if 'assume' in src.lower():
        return 'runtime assumption in the test (Assume/Assumptions)'
    return 'skipped by the test framework (no annotation found)'


total = failures = errors = skipped = 0
skips = []
for path in results:
    root = ET.parse(path).getroot()
    suites = [root] if root.tag == 'testsuite' else root.findall('testsuite')
    for s in suites:
        for case in s.findall('testcase'):
            total += 1
            if case.find('failure') is not None:
                failures += 1
            elif case.find('error') is not None:
                errors += 1
            elif case.find('skipped') is not None:
                skipped += 1
                cls = case.get('classname', '')
                name = case.get('name', '')
                skips.append((cls.split('.')[-1], name, reason(cls, name)))

print('=' * 70)
print('Skipped test report for %s (%d skipped)' % (module, skipped))
for cls, name, why in sorted(skips):
    print('Skipped test: %s.%s - %s' % (cls, name[:80], why[:140]))
passed = total - failures - errors - skipped
print('=' * 70)
print('TEST RESULT %s: tests: %d, passed: %d, failed: %d, errors: %d, skipped: %d (from %d result files)'
      % (module, total, passed, failures, errors, skipped, len(results)))
if total == 0:
    print('ERROR: no test results found')
    sys.exit(1)
sys.exit(1 if failures or errors else 0)
