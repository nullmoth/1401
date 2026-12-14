# Contributing

Bug reports and pull requests are welcome.

## Reporting a bug

Press Send logs in 1401 (Windows) or the 1401 Mac app. It gives you a report ID like `NM-ABCD1234`. Open an issue
with that ID and describe what you see in a few sentences of your own.

## AI tools are welcome, unchecked output is not

We use AI tools on this project and you can too. What matters is that a human maintainer can review, understand and
keep what you send. So:

- You are responsible for every line, whoever or whatever typed it. Read it, understand it, and be ready to answer
  review questions about it yourself.
- Check it before you send it: build it, run it on real hardware, and say what you ran and what it printed. Kernel
  and driver changes must have booted on a real machine.
- Say in the PR if an AI tool wrote a large part of the change. It is not a mark against you; it tells the reviewer
  where to look harder.
- No pasted chat output: no long generated descriptions, no invented results, no "say the word and I will add it".
  A short description in your own words is worth more than a long generated one.
- Keep it small and plain. Code a human can follow beats clever code nobody can maintain.

Contributions that are clearly unchecked (code that does not build, tests that were never run, descriptions that do
not match the change, made-up logs or measurements) are closed without review.

## Pull requests

- One change per pull request, and say what you tested: your PC, the stick, what you ran and what it printed.
- Keep the description short: what was wrong, what you changed, how you tested it. Link the issue.
- Run the tests before you open it: `python3 -m unittest discover -s tests -t . -p 'test_*.py'`.
- Sign off every commit (`git commit -s`). It certifies you wrote the change or may submit it under this
  repository's licence (Developer Certificate of Origin, <https://developercertificate.org>).

Setting up, the repository map, the full tests and the rules for changes are in `DEVELOPING.md`.
