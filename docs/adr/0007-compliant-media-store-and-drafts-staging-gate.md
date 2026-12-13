# Compliant Dual-Mode Media Ingestion, Open-License Exam Aggregation, and Drafts Staging Gate

We decided to implement online course companion workflows through public subtitle extraction plus a split-screen/embedded web playback + local speech transcription path alongside full native local media parsing, aggregate full-stage (K–12 through grad/competition) Store packs solely from open-licensed catalogs and non-auth public web/PDF extraction with plugin extensibility—strictly banning login-bypass or paywall scrapers—and route all AI-generated notes, flashcards, and self-authored quizzes through the Drafts staging box for explicit user confirmation.

## Considered Options

- **Embed site-specific scraping/DRM download binaries (e.g., `yt-dlp`) or login-bypass exam crawlers**: Provides smooth automatic downloads briefly, but creates severe copyright liability, constant anti-bot breakage for public users, and store/AV rejection.
- **Write AI-generated flashcards and quizzes straight to active decks**: Faster zero-click capture, but allows imperfect web/LLM extractions to silently pollute spaced-repetition queues and concept mastery.

## Consequences

- Public distributions stay legally clean, predictable offline, and resilient to external platform anti-scraping churn.
- Learners retain explicit editorial sovereignty over every note, flashcard, and practice item entering their permanent repository.
