# Even Steven

A real, unedited build. [PLAN.md](PLAN.md) is all that went in. Claude, Gemini and GPT planned it, built it and attacked it with
"standard" thinking in 13 and a half minutes.

| Part | Built by | Attacked by | |
| --- | --- | --- | --- |
| Shared base | Claude | | |
| Expense reader | Gemini | Claude | held |
| Fair shares | GPT | Gemini | held |
| Terminal picture | Claude | Gemini | held |
| Assembly | Claude | GPT, GPT, then Gemini | broken twice, repaired twice, then held |

What GPT found in the assembly, each time with a test that really failed:

- a file that ends in the middle of a UTF-8 byte order mark was accepted instead of refused
- of two unreadable files, the error did not say which one was meant

Both tests are still in [tests/](tests/), next to all the others: 132 pass. What it shows on its first run is in
[FIRST_RUN.txt](FIRST_RUN.txt).
