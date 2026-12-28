# TDS timestamped lecture search

A dependency-free search client for an AI agent, hosted as static files on GitHub Pages. The Python build runs outside the agent and uses publicly available English captions. The agent retrieves only a few short posting lists per question.

## Deploy on GitHub

1. Create your own uniquely named GitHub repository. GitHub Pages can be public from a public repository; if your GitHub plan supports Pages from a private repo, prefer that to avoid publishing your source code. The resulting Pages site itself must allow an unauthenticated GET.
2. Upload the **contents** of this directory, including the hidden `.github/workflows/deploy.yml` and `.gitignore`, to the main branch. Do not upload just the zip.
3. In **Settings → Pages → Build and deployment → Source**, select **GitHub Actions**.
4. Open **Actions → Build lecture index and deploy Pages → Run workflow**. Leave the prebuilt option off on the first run. Caption collection may take many minutes. The workflow caches successful captions across runs and schedules a daily refresh.
5. Wait for the build and deploy jobs. Open the Pages URL from the deploy job, then append `/coverage.json`. Verify a substantial percentage of discovered videos have captions. A metadata-only record is not an adequate substitute for an English transcript.
6. Open `/skill.md`. Submit that full HTTPS URL after testing. The file must return plain Markdown and must stay accessible. Do not share your own site URL or use someone else's data server.

No Cloudflare account, Hugging Face Space, GitHub personal access token in the skill, or paid LLM service is required.

## If GitHub's runner cannot collect captions

Public video captions may be missing, disabled or unavailable to hosted runners. In that case use your own computer to collect accessible captions. Do not bypass access restrictions. Transcripts are cached locally so an interrupted build can be resumed.

On macOS/Linux, from the project directory:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python build.py --base-url https://YOUR-USERNAME.github.io/YOUR-REPOSITORY
```

If needed, run the build again later; it skips previously collected captions. If playlist retrieval fails, its already-known IDs remain in cache. You can also run `--no-playlists` for an initial direct-link-only build, then a normal build to improve coverage. Do not use the limited `--only` sample flag for final deployment.

If the normal GitHub workflow fails because captions were unavailable, deploy the generated local index:

```bash
git add -f site/
git commit -m "Publish locally collected lecture index"
git push
```

The workflow automatically detects committed `site/skill.md` and uses the generated index. In that mode the scheduled build does **not** refresh your locally collected data: repeat the local build and push new site files when lectures are added. The workflow replaces the skill base URL using Pages configuration, so the correct user-owned URL is served.

Don't commit `.cache/` (raw caption cache) or any credentials. The publication contains small search snippets and timestamp references rather than the whole transcript corpus.

## Test

Replace the domain below with your own deployment URL:

```bash
BASE='https://YOUR-USERNAME.github.io/YOUR-REPOSITORY'
curl -fsSL --max-time 10 "$BASE/coverage.json"
curl -fsSL --max-time 10 "$BASE/skill.md"
curl -fsSL --max-time 12 "$BASE/search.sh" -o /tmp/tds-search.sh
time bash /tmp/tds-search.sh "$BASE" fastapi vercel deploy
time bash /tmp/tds-search.sh "$BASE" sqlite create table
time bash /tmp/tds-search.sh "$BASE" google cloud deploy
time bash /tmp/tds-search.sh "$BASE" rag embeddings vector database
```

Check the YouTube English transcript near each returned timestamp. Record the first relevant result, elapsed time, and whether a second keyword query was necessary. Try your own questions across older and newer course modules. Give the actual served skill to your chosen small agent and check that the response is valid JSON and has at most five distinct eligible timestamped links. The search helper itself returns candidates (not the final JSON); the agent follows the skill to select results.

## Design and coverage

- Discovers direct video URLs from the official course repository, archived lecture links, term folders, live-session playlist TSV, and linked playlists/official channel.
- Retrieves available English captions with a short delay, caching results by video ID and stopping on a rate limit.
- Indexes 90-second caption windows with 45-second overlap, using BM25 keyword relevance with a lecture-title signal.
- Stores at most 90 candidates per indexed term, allowing the basic bash helper to fetch up to 8 small files in parallel; deduplicates nearby moments.
- Official links without captions can be weak fallback; they are explicitly labelled rather than pretending to have transcript evidence.
- There is no semantic embedding model. Success depends on actual caption coverage, sensible technical keywords, and manual validation.

Course source: https://github.com/sanand0/tools-in-data-science-public
Course site: https://tds.s-anand.net/
