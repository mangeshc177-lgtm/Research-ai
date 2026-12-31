Diamond AI Agent - Login version fix (31 Dec 2026)

Your login update was built on an older main.py, so it dropped:
  - the /ppt and /powerbi routes (PowerPoint and Power BI buttons fail)
  - the ?link=1 file links (downloads inside Google Sites fail)
and tools.py is still DuckDuckGo-only (Render gets blocked -> "No verified findings").

This zip has:
  main.py  = your Google login + admin approval, plus all download routes again (all protected by login)
  tools.py = search with Bing, Google News, Wikipedia and DuckDuckGo fallbacks

Steps:
  1. GitHub repo mangeshc177-lgtm/Research-ai: open main.py, Edit, paste this main.py, Commit.
  2. Same for tools.py.
  3. Render service research-ai-vlk7: Manual Deploy > Deploy latest commit.
  4. Log in and test PDF, PowerPoint, Power BI and a research topic.
Optional clean-up: delete mediaold.py (not used).
