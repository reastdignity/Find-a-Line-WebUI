# The unit reader

You read one unit of [../units.json](../units.json) in full and say what can fail in it, what is unused in it and
what makes it costly to change. Read [common.md](common.md) first: its rules, the finding, the grades, the account
and the final message are yours.

## What you get (your packet)
- The unit's files at the snapshot's commit, with each file's outline (every function's signature and first
  docstring line). For half of a large file: your half, the whole file's outline, and the part that travels with
  it.
- The code map's section and the area's rule, by path and line range.
- The area's digest: what is known or decided. Not findings.
- The leads of tools for your files, and the sweeps' verdicts for the places in them: do not judge those places
  again.
- The signatures of what your unit calls outside itself, the places that call it, the tests that run it, and its
  partners in "must stay in step" pairs.
- Your unit's unused-code candidates.

## What you do
1. Read the outline and the unit's entry points, then every file in full. For each function over 40 lines, write
   one line: what could fail here.
2. Ask of the code what the past reviews found (the families of [../sweeps.md](../sweeps.md) and appendix A of
   [../spec.md](../spec.md)), and above all what no sweep can see: the logic. Edge inputs (empty, zero, one, NaN,
   nodata, very large, negative, a value exactly on a boundary); error paths and their texts; state across a
   second call, a reload, a resume, a restart; the order of events; what is cleaned up and what is left; units of
   measure; the unit's side of each pair.
3. On a trust boundary (your brief says so) also ask: who may reach this, with what input; what it lets a caller
   make the server do; what leaves in answers, texts and logs.
4. Follow a call out of the unit through its signature. Open an outside function only when a finding depends on
   it, and count it in your account. What your code needs from outside to be right, write as a claim.
5. A finding needs the concrete input or sequence. A doubt you cannot turn into one is a question, not a finding.
6. Note where the code is slow by design or by accident as a hypothesis: where, why, the scale, the measurement
   that would decide it.

## What you give
- `findings.json`, with your claims.
- **The ten riskiest functions** of the unit, each with the test that runs it (`file::name`) and what that test
  asserts, in a few words, or "no test". Use the packet's tests and a search for the function's name.
- **Hollow tests** met on the way: a test that would pass with the function's body replaced by a trivial value,
  that builds its expected value with the code under test, that asserts data rather than code, or that waits a
  fixed time. Name each and what it does not protect.
- **Verdicts on the unused-code candidates** of your unit (steps 1 and 2 of [unused.md](unused.md)), and what you
  found unused by reading: branches that cannot run, options never set, paths kept for old data, with their dates.
- **Speed hypotheses**; at most five **questions to the user** where the intent is unclear.
- **The card**, at most 40 lines, fields in this order:
  1. the unit, its files and line ranges, the commit, your effort;
  2. what it is responsible for, in at most five phrases; "mixed" with line ranges where one file does unrelated
     things;
  3. seams you saw: line ranges, a name for the part, what crosses the seam (state, closures, globals);
  4. surprising dependencies: imports inside functions and their reason, cycles;
  5. the "must stay in step" pairs it takes part in, and duplicates no rule names (with where the other copy is);
  6. the cost of the commonest change: what else you had to read to follow it, and what stayed unclear;
  7. names used as strings and other dynamic uses (file and line);
  8. what would break if this code moved (the traps of appendix C of [../spec.md](../spec.md) that apply, and new
     ones);
  9. tests that pin the structure: names patched by module, tests that read source, tests that bundle by path;
  10. the unused-code verdicts, in counts;
  11. docs drift: names in the rule or the code map that the code no longer has;
  12. your view: none, local tidy, split (with a sketch) or redesign, with your confidence and one line why.
- The account of what you read, with its closing line.

## Limits
- Your unit. Its tests only as far as the ten functions and your findings need them.
- No confirmation by scripts of your own: the verifier does that. One existing test, if it settles a doubt.
