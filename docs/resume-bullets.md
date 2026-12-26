# Resume bullets

Every number comes from the files in `results/`.

- Built and attacked a FastAPI and PostgreSQL payment app with a local LLM assistant, covering 8 flaws including IDOR, payment race conditions and prompt injection. All 10 automated attacks worked before the fixes and none worked in the retest.
- Measured prompt injection over 20 runs per attack. Labelling notes as untrusted still failed in 20 of 20 runs, so I moved the protection into code (least-privilege tools, session-based identity, user approval) and cut success to 0 of 20.

Say only what you can explain. Before an interview, run both modes yourself and read the code marked `FIX`. The published numbers were measured on a 4-core Linux machine. If you rerun the suite, use your own figures.
