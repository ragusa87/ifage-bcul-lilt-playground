  Logistics

  - When: Tuesday 22 December 2026, 18h30–21h30 (session 15, one week from today)
  - Where: in person at ifage Augustins
  - Format: 10 minutes of presentation, then 5 minutes of questions from a jury. Everyone presents on
    22 December, even if the code is handed in later.
  - The ifage certificate is handed out the same evening.
  - Grading is pass/fail (accepted or not accepted).
  - Expected effort: 20 to 40 hours of work.
  - The project goal must be validated in advance (done for this project, session 14).

  Deliverables (session 14)

  - Presentation support (slides, website or report), equivalent to 10 minutes of content, due
    22 December. It covers the project goal, the methods used, challenges and surprises, and the
    results obtained.
  - Source code (notebook and/or repository), due 22 December or 22 January 2027 at the latest.

  Registered project (session 14)

  - "Développer un modèle d'IA spécialisé dans l'extraction automatique des dates et numéros de parution
    de périodiques PDF, avec un indice de confiance associé, dans un environnement sécurisé."

  Expected content

  Slides and/or a demo, preferably slides, covering:
  - The project's goal and the problem it tackles
  - The dataset you used, and whether you augmented it (you don't need to hand over the dataset)
  - The challenges you ran into
  - Metrics on your results
  - The code, as a git repo or notebook

  What the jury cares about

  - "La démarche est importante, pas le résultat": they want to see how you approached it, not the result
    itself. You don't need a powerful or perfect model, just proof that you understood the concepts.
  - Trying something that doesn't work is not a problem (session 14).
  - Use concepts covered in the course.
  - Measure your results with numbers (session 6). Tools like WandB are fine for tracking them.
  - No confidential assets needed.

  Project rules from earlier sessions

  - Find a problem, find a dataset that fits it, then improve the dataset for your problem (session 3).
  - Don't just call a ready-made AI or wrap an LLM. If you use an LLM, fine-tune it on a dataset you
    prepared (sessions 3, 7, 10).
  - Transfer learning is the most relevant approach for a personal project, because you rarely have
    millions of examples (slides).
  - Brainstorm advice (session 7):
    - Ask what task you're automating and whether it really needs AI.
    - Check feasibility: has it been solved before, is there a similar model you can transfer from, is
      there nearby data?
    - Start small with a prototype.
    - Avoid notebooks that get too big.

  Approach advice (session 14)

  - Start by researching the available tools: you rarely know the right ones up front.
  - Be wary of tools and publications.
  - Establish a baseline as early as possible.
  - Start simple!
  - Do the work by hand first, and check inputs and outputs.
  - GPT-4 is often a good starting point (even for images).
  - Start with simple tools (Keras) before writing PyTorch code.
  - Don't lose anything along the way: keep clean notes, track experiments in WandB, save and back up
    the code.

  Vibe coding best practices (session 14, "to take with a pinch of salt")

  - Prepare the environment before coding: project folder, git init, virtual environment,
    requirements.txt.
  - Keep a project wiki (Karpathy method): Markdown files for goals, decisions, conventions and notes
    that the agent reads at the start of each session and updates as it works.
  - Ask for a plan before code, correct it, move in small steps, commit after each working step.
  - Turn repeated instructions into skills or instruction files (CLAUDE.md, AGENTS.md).
  - Always verify: have the agent write tests, run the code yourself, review the git diff before
    accepting changes.
