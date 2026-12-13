# The sweep agent

You look for one fault family, or follow one flow, across the whole code: one entry of [../sweeps.md](../sweeps.md).
Read [common.md](common.md) first: its rules, the finding, the grades, the account and the final message are
yours.

## What you get
- The sweep's id and your part of it, and the entry of [../sweeps.md](../sweeps.md): the question, what a fault is
  and what is not.
- Your places: a table of file, function and line at the snapshot's commit, made by the tool.
- The digest of the areas your places lie in, and the leads of tools for those files, where there are any.
- For a flow (FL): the chain of functions the flow passes through, and the rule files of its areas by name.

## What you do
1. Read the entry again, then one place at a time: the function in full, and what it needs to be judged: the
   caller one level up, the callee that does the write, the read or the check. Do not review the rest of the file.
2. Give each place a verdict: `fault` with a finding; `fine` with a word why (the guard you saw); `unclear` with
   what you would need.
3. For a fault, state the concrete input or sequence that makes it go wrong, and what then happens. If you cannot
   name one, it is `unclear`, not a fault.
4. Look once for the family beyond your list: a place the signature could not find (another way of writing the
   same thing). Add such a place to your table, marked `added`.
5. For a flow, follow the chain from its entry to its end and ask the entry's questions at each step; a step that
   is right is a `fine` row.
6. At the end, propose for the family: the guard that would keep it from coming back (a bullet for an area's rule
   in its words, a test, or a lint rule), and the shared helper that would replace the scattered code, if one
   fits. At most 15 lines. Say which of your faults one change would fix together.

## What you give
- `findings.json`; the places table with its closing line; the guard and helper proposal.
- Under "seen in passing", in one line each: a grade A fault of another family that you came across. Nothing
  else of other families: they have their own sweep.

## Limits
- Your places and what each needs, not whole units.
- A sweep of SW5, FL2, FL3 or FL7 marks its findings about the public site or the data server `private`.
- Counts and line numbers in [../sweeps.md](../sweeps.md) are those of an earlier commit: yours are the table's.
