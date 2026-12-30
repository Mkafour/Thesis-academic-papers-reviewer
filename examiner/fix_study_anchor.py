"""Fixes a real gap in the study-anchor filter: a negative/null result like 'The results do not
indicate that the intervention significantly reduced costs.' is clearly study-specific but matched
none of the three original anchor checks (digit, explicit 'this study' phrasing, decision verb),
so it was wrongly dropped before ever becoming a Ledger Item question. Reusing the existing
_DIRECT_EVIDENCE_PATTERN plus a short list of result-referencing phrases closes that gap."""
path = "app/pipeline/viva.py"
with open(path, "r", encoding="utf-8") as f:
    content = f.read()

old = (
    '    if _STUDY_DECISION_PATTERN.search(text):\n'
    "        return True\n"
    "    return False\n"
)
new = (
    '    if _STUDY_DECISION_PATTERN.search(text):\n'
    "        return True\n"
    "    if _DIRECT_EVIDENCE_PATTERN.search(text):\n"
    "        return True\n"
    '    if re.search(r"\\b(the results|the findings|the data|the intervention|the sample|the analysis|"\n'
    '                 r"the participants|the respondents)\\b", text, re.IGNORECASE):\n'
    "        return True\n"
    "    return False\n"
)

n = content.count(old)
assert n == 1, f"expected exactly 1 match, found {n} - paste `grep -n '_has_study_anchor' -A 12 app/pipeline/viva.py` if this fails"
content = content.replace(old, new, 1)
with open(path, "w", encoding="utf-8") as f:
    f.write(content)

import ast
ast.parse(content)
print("Fixed and verified it parses.")
