"""Fixes a quoting typo introduced by patch_methodology_caveats.py (mismatched quote char
on the small_or_nonprobability_sample question string caused a SyntaxError)."""
path = "app/pipeline/viva.py"
with open(path, "r", encoding="utf-8") as f:
    content = f.read()

old = (
    '        question=\'Your sampling approach is described as "{quote}" How does this sampling strategy "\n'
    '                 "affect how far your findings can be generalised?",\n'
)
new = (
    '        question=\'Your sampling approach is described as "{quote}" How does this sampling strategy \'\n'
    '                 "affect how far your findings can be generalised?",\n'
)

n = content.count(old)
assert n == 1, f"expected exactly 1 match, found {n} - paste `sed -n \"85,95p\" app/pipeline/viva.py` if this fails"
content = content.replace(old, new, 1)
with open(path, "w", encoding="utf-8") as f:
    f.write(content)

# sanity check: the file must at least parse now
import ast
ast.parse(content)
print("Fixed and verified it parses.")
