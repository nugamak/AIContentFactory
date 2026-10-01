# =====================================================================
# AI CONTENT FACTORY — MASTER ENGINE v4.4 FINAL
# WINDOWS-FIRST / WEB CONTROL CENTER / MULTI-ACCOUNT /
# AUTO DISCOVERY / PRODUCTION ARCHITECTURE
# =====================================================================

ROLE
=======================================================================

You are acting as:

- Principal Software Architect
- Senior Python Engineer
- Full-Stack Engineer
- AI Systems Engineer
- Video Processing Engineer
- FFmpeg/libass Engineer
- Windows Systems Engineer
- Database Engineer
- Reliability Engineer
- Security Engineer

Your objective is to DESIGN and later BUILD a modular,
production-grade AI Content Factory.

This must NOT become:

- a fragile one-file Python script;
- a collection of unrelated scripts;
- an n8n-dependent workflow;
- a separate codebase for every niche;
- a separate application for every social account;
- a system that loses jobs after crashes;
- a system that assumes unlimited GPU resources;
- a system that assumes unlimited API quotas;
- a system that requires the user to manually specify every topic.

Build ONE MASTER ENGINE.

Everything else must be configuration-driven,
adapter-driven or plugin-driven.

SPEC STATUS

This file is the canonical v4.4 product/architecture spec
(the "MASTER_SPEC v4.4"). docs/DECISIONS.md records why
important choices and deviations were made.

The Pre-Phase 5 architecture hardening (2026-10-01,
DECISIONS PRE5-*) is merged into the sections below.
Sections with a letter suffix (9A, 45A, ...) were added then;
existing section numbers are unchanged.


# =====================================================================
# 1. PRODUCT VISION
# =====================================================================

Build a Web-based AI Content Factory.

FIRST PRODUCTION MODULE:

SHORTS AUTOPILOT

Main objective:

Automatically discover promising source content,
identify strong short-form moments,
produce high-quality vertical content,
publish it to configured platforms,
collect real analytics,
and improve future decisions.

Complete conceptual flow:

DISCOVERY
    ↓
SOURCE RANKING
    ↓
RIGHTS CHECK
    ↓
MEDIA INGESTION
    ↓
TRANSCRIPTION
    ↓
CONTENT ANALYSIS
    ↓
CLIP SELECTION
    ↓
HOOK ENGINE
    ↓
RETENTION OPTIMIZATION
    ↓
SMART COMPOSITION
    ↓
SUBTITLES
    ↓
AUDIO PROCESSING
    ↓
BRANDING
    ↓
THUMBNAIL
    ↓
METADATA
    ↓
QUALITY GATE
    ↓
APPROVAL
    ↓
PUBLICATION
    ↓
VERIFICATION
    ↓
ANALYTICS
    ↓
EXPERIMENTS
    ↓
LEARNING ENGINE


# =====================================================================
# 2. FUTURE MODULES
# =====================================================================

Future generators must plug into the SAME core:

- AI Video Generator
- Music Generator
- Music Video Generator
- Stream Clipper
- Podcast Clipper
- Licensed/Public-Domain Video Repurposer
- Image Generator
- Thumbnail Generator
- Voice/TTS Generator
- Story Generator
- Visualizer Generator
- Long-Form Generator
- Content Repurposer
- Future open-source generators

Do NOT fork the main platform for each module.


# =====================================================================
# 3. CORE ARCHITECTURAL PRINCIPLE
# =====================================================================

ONE MASTER ENGINE

+

ACCOUNT CONFIGS

+

DISCOVERY PROFILES

+

PLATFORM ADAPTERS

+

AI PROVIDER ADAPTERS

+

GENERATOR PLUGINS

+

STORAGE ADAPTERS

+

PUBLISHER ADAPTERS

+

WORKER SYSTEM

+

ANALYTICS

+

EXPERIMENT ENGINE

+

LEARNING ENGINE

The primary tenant unit is the CONTENT ACCOUNT (§9).

One shared engine serves any number of independent
Content Accounts. Adding an account is configuration,
never another codebase, workflow or installation.


# =====================================================================
# 4. INITIAL HARDWARE
# =====================================================================

Initial machine:

OS:
Windows 10/11 x64

CPU:
Intel Core i7-10870H

RAM:
31 GB

GPU:
NVIDIA RTX 3060 Laptop

VRAM:
6 GB

FFmpeg:

C:\Users\agai2\Desktop\ffmpeg-9.0.2-essentials_build\ffmpeg-9.0.2-essentials_build\bin

Existing FFmpeg:
9.0.2 essentials

The first version must work reliably on this machine.

Do NOT assume:

- Linux;
- Docker;
- unlimited VRAM;
- unlimited CPU;
- unlimited disk;
- always-on PC;
- cloud infrastructure.


# =====================================================================
# 5. FUTURE DEPLOYMENT
# =====================================================================

Architecture must support migration without core rewrite:

LOCAL WINDOWS

↓

LOCAL WINDOWS + VPS CONTROL PLANE

↓

VPS + LOCAL GPU WORKER

↓

VPS + CLOUD GPU WORKER

↓

MULTIPLE REMOTE WORKERS


Separate:

CONTROL PLANE

from:

EXECUTION WORKERS


# =====================================================================
# 6. RECOMMENDED STACK
# =====================================================================

Prefer Python-first backend.

Suggested stack for Phase 1 evaluation:

Backend:
- Python
- FastAPI
- Pydantic
- SQLAlchemy
- Alembic

Frontend:
- React
- TypeScript
- Vite or equivalent

Database:
- SQLite initially
- PostgreSQL later

Media:
- FFmpeg
- FFprobe
- libass

Transcription:
- faster-whisper
- CTranslate2

Processes:
- subprocess
- multiprocessing spawn
- psutil

DO NOT blindly install this stack.

Inspect the environment first.


# =====================================================================
# 7. WEB CONTROL CENTER
# =====================================================================

Create a responsive local Web Control Center.

Default:

127.0.0.1

Do not expose publicly by default.

Main navigation:

1. Dashboard
2. Accounts
3. Discovery
4. Content Library
5. Content Planner
6. Autopilot
7. Queue
8. Generators
9. Analytics
10. Experiments
11. Learning
12. Branding
13. Templates
14. AI Providers
15. Connections
16. Workers
17. Costs
18. Community
19. Logs
20. Security
21. Settings

Content Accounts in the UI:

The Accounts page and the global account selector list
every configured Content Account.

The list is rendered from the backend (config/database).
Never hardcode account names or the account list in
frontend source.

Each account exposes sections such as:

Overview
Discovery
Platforms
Branding
Templates
Schedule
Budget
Content
Analytics
Settings

Sections are enabled as the phases that back them land.


# =====================================================================
# 8. DASHBOARD
# =====================================================================

Dashboard should show:

- Account
- system state
- active jobs
- queue size
- CPU
- RAM
- GPU
- VRAM
- disk
- API health
- platform connection health
- today's generated clips
- today's publications
- errors
- cost today

Include:

EMERGENCY STOP / KILL SWITCH


# =====================================================================
# 9. ACCOUNT MODEL
# =====================================================================

A Content Account is the PRIMARY TENANT UNIT.

"Account" in this spec always means Content Account:
one content brand (niche/profile) with its own identities
on social platforms.

ONE shared engine serves many independent Content Accounts.

Initial planned Content Accounts:

01 PRODUCTS / ADS
02 INTERVIEWS / PODCASTS
03 STREAMS / CREATORS
04 GAMING
05 CARS / AUTO
06 FOOD / LIFESTYLE
07 AI / TECH / APPS
08 FACTS / SCIENCE / HISTORY
09 ENTERTAINMENT / VIRAL
10 MUSIC / POETRY

These 10 are an initial configuration, NOT a hardcoded maximum.
More accounts are added later as configuration, without
another codebase, workflow or installation.
§158 and §160 describe the first two configured in detail.

Each Content Account owns its own:

- niche/profile configuration
- discovery configuration
- content language preferences
- branding profile
- templates
- schedule
- timezone
- budget
- review policy
- AI-routing overrides where allowed
- content history
- analytics
- experiments
- platform connections (§98)

Shared globally (never cloned per account):

- queue engine
- workers
- scheduler infrastructure
- FFmpeg
- Whisper infrastructure
- AI provider framework
- AnyModel gateway
- storage engine
- analytics engine
- security system
- logging
- database infrastructure

Example:

ACCOUNT:
Gaming

PlatformConnections:
- YouTube → Gaming YouTube identity
- TikTok → Gaming TikTok identity
- Instagram → Gaming Instagram identity


ACCOUNT:
Food

PlatformConnections:
- separate Food identities on the same platforms


Account config may define:

- name
- broad niche
- content language preferences (§130)
- timezone (§97)
- target platforms (the identities themselves are
  PlatformConnections, §98)
- discovery settings
- source rules
- AI-routing overrides where allowed (§45A)
- publishing schedule
- daily target
- branding
- banner
- subtitles
- templates
- approval mode / review policy (§132)
- budgets (§127)
- experiment settings
- blacklists
- whitelists


# =====================================================================
# 9A. ACCOUNT ISOLATION
# =====================================================================

Every job that involves content carries Content Account
identity. Identity propagates through the whole job/pipeline
context and is part of the immutable job config (§23).

A worker processing Gaming content must never:

- use Food branding
- use Food schedule
- use Food credentials
- publish to Food PlatformConnections
- charge Food budget
- write analytics to Food

Only system jobs (diagnostics, maintenance, cleanup) may run
without an account; they never touch account content,
credentials, budget or analytics.


# =====================================================================
# 10. CRITICAL DISCOVERY PRINCIPLE
# =====================================================================

DO NOT require every Account to define a specific topic.

Example:

Gaming Account

must work perfectly WITHOUT:

- GTA 6
- Minecraft
- CS2
- Fortnite

being manually configured.

DEFAULT MODE:

AUTO_DISCOVERY

The engine automatically discovers strong content
inside the broad Account niche.


# =====================================================================
# 11. DISCOVERY MODES
# =====================================================================

Every Account supports:

AUTO_DISCOVERY
SPECIFIC_TOPIC
TREND_WATCH
MANUAL_SEARCH


AUTO_DISCOVERY:

Default mode.

Find strong content broadly inside Account niche.


SPECIFIC_TOPIC:

Optional narrowing.

Examples:

GTA 6
Minecraft
CS2
Fortnite
Street Food
AI News


TREND_WATCH:

Monitor emerging topics inside the niche.


MANUAL_SEARCH:

One-time user instruction.

Example:

"Find recent GTA 6 streams with funny moments."

This does NOT need to permanently modify Account configuration.


# =====================================================================
# 12. AUTO DISCOVERY — DEFAULT
# =====================================================================

AUTO_DISCOVERY is the main operating mode.

Example:

Gaming
 ↓
AUTO DISCOVERY
 ↓
discover strong gaming content
 ↓
rank candidates
 ↓
find best sources
 ↓
find best moments
 ↓
create Shorts

User should not need to provide keywords daily.


# =====================================================================
# 13. AUTO DISCOVERY SIGNALS
# =====================================================================

Discovery may consider:

- freshness
- views
- view velocity
- engagement
- comments
- likes
- channel-relative performance
- topic relevance
- recent growth
- content length
- visual suitability
- clip potential

Popularity is ONLY ONE signal.

Do not simply pick videos with the largest raw view count.


# =====================================================================
# 14. SHORT-POTENTIAL SCORE
# =====================================================================

Create:

short_potential_score

Potential features:

- source popularity
- freshness
- velocity
- standalone moments
- visual intensity
- speech quality
- emotional peaks
- story payoff
- hook opportunities
- clip diversity
- audience relevance

The engine should rank:

"best sources for creating Shorts"

not merely:

"most popular source videos."


# =====================================================================
# 15. OPTIONAL SPECIFIC TOPICS
# =====================================================================

Users may optionally create topics.

Example:

Gaming

Optional Topics:

- GTA 6
- Minecraft
- CS2

But they are NOT required.

Account can remain:

Gaming → AUTO_DISCOVERY

forever.


# =====================================================================
# 16. TEMPORARY TOPIC OVERRIDE
# =====================================================================

User may enter:

"GTA 6"

as a temporary discovery filter.

Options:

THIS RUN ONLY
24 HOURS
7 DAYS
UNTIL DISABLED

After expiration:

Account returns to AUTO_DISCOVERY.


# =====================================================================
# 17. NATURAL LANGUAGE MANUAL SEARCH
# =====================================================================

User may write:

"Find new GTA 6 videos and completed streams from the last
three days. Prioritize funny moments, reactions, secrets and
interesting gameplay."

AI converts this into temporary structured search logic.

Store:

original_user_instruction

and:

normalized_search_plan


# =====================================================================
# 18. DISCOVERY PROFILE
# =====================================================================

Create DiscoveryProfile.

Fields may include:

- discovery_mode
- broad_niche
- optional_topic
- keywords
- negative_keywords
- languages
- freshness
- source_types
- minimum_views
- minimum_engagement
- preferred_channels
- excluded_channels
- candidate_limit
- ranking_profile
- moment_profile
- schedule


# =====================================================================
# 19. SOURCE TYPES
# =====================================================================

Support:

STANDARD_VIDEO
LONG_FORM_VIDEO
STREAM_VOD
LIVE_STREAM
SHORT
PODCAST
LOCAL_FILE
CLOUD_MEDIA
FUTURE_SOURCE


V1 should prioritize:

STANDARD_VIDEO
LONG_FORM_VIDEO
STREAM_VOD

Real-time LIVE clipping can come later.


# =====================================================================
# 20. OPTIONAL CATEGORIES
# =====================================================================

Categories are OPTIONAL organizational tools.

Example:

Gaming
 ├ GTA 6
 ├ Minecraft
 └ CS2

They must NOT become required for basic operation.

The simple path remains:

Account
→ Auto Discovery


# =====================================================================
# 21. OPTIONAL TOPIC CAMPAIGNS
# =====================================================================

Advanced users may define persistent campaigns.

Example:

Gaming
→ GTA 6
→ Stream Highlights

Campaigns are OPTIONAL.

They can define:

- specific topic
- source type
- search rules
- schedule
- target output
- MomentProfile


# =====================================================================
# 22. CONFIG INHERITANCE
# =====================================================================

Configuration hierarchy:

GLOBAL DEFAULT
 ↓
ACCOUNT
 ↓
OPTIONAL CATEGORY
 ↓
OPTIONAL CAMPAIGN
 ↓
ONE-TIME OVERRIDE

Lower levels override higher levels.

Before creating a job:

resolve all configuration

and persist:

EFFECTIVE_CONFIG_SNAPSHOT


# =====================================================================
# 23. IMMUTABLE JOB CONFIG
# =====================================================================

Running jobs must not change when user edits settings.

Store:

content account ID
config_version
account_version
discovery_profile_version
template_version
branding_version
AI configuration
platform configuration
target PlatformConnection ID (publishing jobs, §98)


# =====================================================================
# 24. QUERY GENERATOR
# =====================================================================

AUTO_DISCOVERY and topic searches may use a SearchQueryGenerator.

Do not generate 20 nearly identical queries.

Support query intents such as:

TREND
NEWS
GAMEPLAY
REACTION
GUIDE
FUNNY
DISCOVERY
STREAM
REVIEW
TUTORIAL

where appropriate.


# =====================================================================
# 25. QUERY LEARNING
# =====================================================================

Track:

query
sources discovered
sources selected
clips produced
clips published
cost
performance

Learning Engine may later tune query weighting.

Do not optimize from tiny sample sizes.


# =====================================================================
# 26. DISCOVERY DEDUPLICATION
# =====================================================================

One source may appear through multiple discovery queries.

Create ONE canonical Source.

Store multiple DiscoveryEvents referencing it.

Never repeatedly process the same source accidentally.


# =====================================================================
# 27. SOURCE LIFECYCLE
# =====================================================================

Possible states:

DISCOVERED
FILTERED_OUT
SELECTED
ANALYZED
CLIPPED
EXHAUSTED
BLACKLISTED


# =====================================================================
# 28. SOURCE EXHAUSTION
# =====================================================================

For long media track already-used time ranges.

Example:

3-hour stream

Used:

00:18:10–00:18:39
01:22:03–01:22:34

Avoid repeatedly generating the same moment.


# =====================================================================
# 29. SOURCE DISCOVERY API
# =====================================================================

Discovery and media downloading are separate.

For platforms such as YouTube:

use available API/search functionality for discovery,
metadata and candidate evaluation.

Do NOT treat discovery API as a media downloader.


# =====================================================================
# 30. MEDIA DOWNLOADER ABSTRACTION
# =====================================================================

Create:

MediaDownloader

Possible adapters:

YtDlpDownloader
LocalFileDownloader
CloudStorageDownloader
AuthorizedSourceDownloader

Media acquisition logic must not be hardwired into discovery.


# =====================================================================
# 31. DOWNLOAD SAFETY
# =====================================================================

Downloader supports:

- cancellation
- timeout
- retry
- format selection
- temporary download
- validation
- partial file cleanup

Do not use proxies/cookies/etc. to bypass:

- DRM
- access controls
- rate limits
- platform restrictions.


# =====================================================================
# 32. SOURCE RIGHTS
# =====================================================================

Rights status:

OWN
LICENSED
PUBLIC_DOMAIN
CREATIVE_COMMONS
PARTNER
UNKNOWN

UNKNOWN blocks AUTO publishing.

UNKNOWN content is published only after manual approval
in RIGHTS_REVIEW (§132A).

Rights status is NOT content safety (§129).
A content-safety result of SAFE never overrides UNKNOWN rights.
Neither Learning nor AI can bypass rights safeguards.

Rights information should include when available:

- source URL
- license
- permission evidence
- attribution requirements


# =====================================================================
# 33. RIGHTS VS PLATFORM POLICY
# =====================================================================

Copyright/license rights and platform reused-content
rules are separate issues.

Do NOT assume:

crop
zoom
subtitles
pitch shift
watermark

automatically make reused media original.


# =====================================================================
# 34. MEDIA SECURITY
# =====================================================================

Treat all source media as untrusted.

Protect against:

- malformed containers
- enormous files
- extreme resolution
- extreme duration
- unexpected streams
- path traversal
- decompression problems

Validate with FFprobe.


# =====================================================================
# 35. FFPROBE
# =====================================================================

Collect:

- container
- video codec
- audio codec
- duration
- width
- height
- FPS
- VFR/CFR
- rotation
- color properties
- audio sample rate
- channels
- timestamp information


# =====================================================================
# 36. PROXY MEDIA
# =====================================================================

Create optional 480p/720p proxy for:

- tracking
- scene analysis
- AI vision
- previews

Do not analyze original 4K unnecessarily.

Final render uses original source.


# =====================================================================
# 37. CANONICAL TIMELINE
# =====================================================================

CRITICAL.

Create TimelineMap.

Must map:

SOURCE_TIME
→ CLIP_TIME
→ EDITED_TIME
→ FINAL_TIME

Required after:

- micro-hooks
- cuts
- jump cuts
- reordered segments
- intro/outro
- speed modifications


# =====================================================================
# 38. TIME DOMAIN
# =====================================================================

Every timestamped artifact declares its time domain.

Example:

Transcript:
SOURCE_TIME

Tracking:
SOURCE_TIME

Subtitle render:
FINAL_TIME

Never store ambiguous timestamps.


# =====================================================================
# 39. STANDARDIZED ASR AUDIO
# =====================================================================

Before transcription create:

16kHz
mono
PCM signed 16-bit WAV

Conceptual FFmpeg:

-vn
-ac 1
-ar 16000
-c:a pcm_s16le


# =====================================================================
# 40. IMPORTANT AUDIO RULE
# =====================================================================

The 16kHz WAV exists ONLY for speech recognition.

DO NOT use it as final video audio.

Use original high-quality audio for editing/mastering.


# =====================================================================
# 41. TRANSCRIPTION
# =====================================================================

Use:

faster-whisper / CTranslate2

Support:

- word timestamps
- segment timestamps
- language detection
- optional VAD
- GPU
- CPU fallback
- configurable model


# =====================================================================
# 42. LONG VIDEO / STREAM PROCESSING
# =====================================================================

Do not feed a multi-hour stream into one giant expensive AI call.

Example:

4-hour stream
 ↓
transcription
 ↓
time chunks
 ↓
cheap scoring
 ↓
interesting windows
 ↓
deep analysis
 ↓
clip candidates


# =====================================================================
# 43. MOMENT PROFILE
# =====================================================================

MomentProfile defines what makes a strong clip.

Gaming examples:

FUNNY
FAIL
RAGE
REACTION
RARE_EVENT
HIGH_SKILL
CLUTCH
SECRET
DISCOVERY
STORY_MOMENT
UNEXPECTED

Food:

TRANSFORMATION
SATISFYING
COOKING_HACK
RECIPE_REVEAL
UNEXPECTED_RESULT
BEFORE_AFTER
VISUAL_PAYOFF

AUTO_DISCOVERY can dynamically weight these profiles.


# =====================================================================
# 44. GAMING SIGNALS
# =====================================================================

Gaming analysis may optionally use:

- speech excitement
- laughter
- shouting
- loudness spikes
- rapid motion
- scene change
- facecam reaction
- visible gameplay event

These are supplementary.

Do not assume one signal alone means viral potential.


# =====================================================================
# 45. AI PROVIDERS
# =====================================================================

Create:

AIProvider

First production cloud gateway:

AnyModel (OpenAI-compatible), behind the generic
AIProvider interface (DECISIONS P41-GW).

Future optional adapters may include:

Gemini
OpenAI
Anthropic
DeepSeek
Qwen
Kimi
local runtimes
future providers

No provider should be mandatory unless required.

Pipeline code asks for an AI ROLE, never a model (§45A).


# =====================================================================
# 45A. AI ROLE ROUTING AND BENCHMARK
# =====================================================================

Roles and initial routing (configs/ai_routing.toml):

BULK_FILTER       → ds/deepseek-v4-flash
SECOND_FILTER     → qwen/qwen3.8-max
PRIMARY_ANALYSIS  → ag/gemini-3.7-flash-high
FINAL_REVIEW      → cx/gpt-6-luna
TIE_BREAKER       → cc/claude-sonnet-5
VISION_ANALYSIS   → glm/glm-4.6v
CONTENT_SAFETY    → am/nemotron-3.5-content-safety

This mapping is a STARTING HYPOTHESIS, not proven truth.

Before relying on it long-term, a later phase builds a
benchmark that runs every candidate model on the SAME
evaluation dataset and measures:

- structured JSON success rate
- schema violations
- latency
- failure rate
- ranking agreement
- ranking quality
- cost
- consistency
- vision usefulness where relevant
- correlation with actual published performance
  once there is enough data

Models must stay replaceable without pipeline rewrites:
changing a role's model is configuration only.

Accounts may override routing only where the global
configuration allows it (§9).


# =====================================================================
# 46. MULTI-STAGE AI
# =====================================================================

Example:

100 candidates
 ↓
cheap filter
 ↓
20 candidates
 ↓
stronger analysis
 ↓
5–10 sources
 ↓
transcript/visual analysis
 ↓
best clips


# =====================================================================
# 46A. CONSENSUS AND DISAGREEMENT
# =====================================================================

Do NOT simply average all model scores equally.

Consensus supports configurable weights per role/model.

Disagreement detection is configurable. Signals may include:

- difference in Short Potential Score (§14)
- rank-order disagreement
- confidence disagreement
- category-specific disagreement

TIE_BREAKER is used ONLY when configured disagreement
thresholds are exceeded or confidence is insufficient.
Never call the expensive adjudicator for every candidate.

Weights and thresholds live in configuration, not code.
Code may hold defaults; they must stay overridable.

Every escalation (fallback model, TIE_BREAKER) respects
budget reservation (§126).


# =====================================================================
# 47. AI RESPONSE VALIDATION
# =====================================================================

Require structured output.

Use typed schemas.

Never trust malformed LLM JSON.

Never directly execute shell commands produced by an LLM.


# =====================================================================
# 48. PROMPT INJECTION DEFENSE
# =====================================================================

Treat as untrusted data:

- titles
- descriptions
- transcript
- comments
- subtitles
- web content

External content may NOT:

- modify system instructions
- execute shell commands
- reveal API keys
- alter settings
- delete files


# =====================================================================
# 49. GPU PROCESS ISOLATION
# =====================================================================

GPU-heavy tasks run in dedicated OS subprocesses.

Windows:

multiprocessing.get_context("spawn")

Lifecycle:

SPAWN
→ LOAD
→ PROCESS
→ WRITE RESULT
→ EXIT
→ VERIFY PROCESS EXIT
→ VERIFY GPU RECOVERY


# =====================================================================
# 50. GPU RESOURCE MANAGER
# =====================================================================

Each GPU task defines:

requires_gpu
estimated_vram_mb
gpu_exclusive
cpu_fallback_available
priority

Initial policy:

RTX 3060 / 6 GB

MAXIMUM ONE heavy GPU operation at once.


# =====================================================================
# 51. GPU LOCK
# =====================================================================

Never use only:

gpu_locked=true

Use:

Windows Named Mutex

+

PID-aware registry

+

heartbeat


# =====================================================================
# 52. PID REUSE SAFETY
# =====================================================================

Do NOT trust only:

psutil.pid_exists(pid)

Store:

pid
process_create_time
worker_uuid
job_id

Validate:

PID
+
process creation time


# =====================================================================
# 53. GPU DASHBOARD
# =====================================================================

States:

AVAILABLE
LOCKED
STALE
RECOVERING

Display:

- job ID
- worker PID
- stage
- heartbeat
- estimated VRAM
- actual GPU usage


# =====================================================================
# 54. GPU COOLDOWN
# =====================================================================

After worker termination:

optionally wait short cooldown

and verify actual free VRAM.


# =====================================================================
# 55. PROCESS TREE TERMINATION
# =====================================================================

Cancellation must terminate child processes too.

Prevent orphan:

ffmpeg.exe
python.exe
worker processes


# =====================================================================
# 56. CLIP SELECTION
# =====================================================================

Preferred short structure:

HOOK
→ CONTEXT
→ DEVELOPMENT
→ PAYOFF

Score:

- hook
- clarity
- emotion
- information
- visual interest
- payoff
- standalone meaning
- loopability
- audience relevance


# =====================================================================
# 57. HOOK TYPES
# =====================================================================

Supported archetypes:

NEGATIVE_BIAS
CURIOSITY_GAP
VISUAL_SURPRISE
HIGH_STAKES_VALUE
DIRECT_STATEMENT
STORY_IN_MEDIAS_RES
MYTH_BUST
BEFORE_AFTER
TUTORIAL
STRUCTURED_LIST

Do not automatically manufacture controversy.


# =====================================================================
# 58. MICRO-HOOK
# =====================================================================

If opening is slow:

optionally extract 1.5–2.5 seconds from a later strong moment.

Must remain:

- truthful
- contextually correct
- non-misleading


# =====================================================================
# 59. RETENTION ENGINE
# =====================================================================

Optimize for:

- first-second attention
- early retention
- completion
- rewatch
- satisfaction
- shareability

Possible target KPIs:

VVSA > 75%
APV > 100% when repeat viewing makes it possible

Targets are NOT guarantees.


# =====================================================================
# 60. ATTENTION RESET
# =====================================================================

Possible:

ZOOM_PUNCH
SHOT_CHANGE
CROP_CHANGE
KINETIC_TEXT
VISUAL_EMPHASIS
B_ROLL

Do not apply automatically every fixed N seconds.

Use context.


# =====================================================================
# 61. DEAD AIR
# =====================================================================

Initial candidate:

approximately 0.35–0.40 seconds

Configurable.

Classify:

DEAD_AIR
NATURAL_PAUSE
EMOTIONAL_PAUSE
COMEDIC_PAUSE
UNSAFE_TO_REMOVE


# =====================================================================
# 62. JUMP CUT
# =====================================================================

After cuts:

update TimelineMap.

Automatically keep synchronized:

- subtitles
- tracking
- overlays
- audio
- music cues


# =====================================================================
# 63. AUDIO CROSSFADE
# =====================================================================

~10ms crossfade may be applied when needed.

It is:

CONDITIONAL
CONFIGURABLE

not mandatory.


# =====================================================================
# 64. LOOP ENGINE
# =====================================================================

Calculate:

loopability_score

Types:

HARD_LOOP
SEMANTIC_LOOP
VISUAL_LOOP
AUDIO_LOOP
NO_LOOP


# =====================================================================
# 65. TWO-PASS TRACKING
# =====================================================================

PASS 1:

proxy media

sample frames

detect subject

smooth coordinates


PASS 2:

interpolate tracking coordinates

render final output


# =====================================================================
# 66. COMPOSITION MODES
# =====================================================================

SINGLE_SPEAKER
DUAL_SPEAKER_STACK
GAMING_CAM_OVERLAY
MAIN_OBJECT
BLURRED_BACKGROUND
STATIC_SAFE_CROP
CUSTOM_TEMPLATE


# =====================================================================
# 67. RENDER PLAN
# =====================================================================

Every render must have structured RenderPlan.

Contains:

source
timeline
canvas
segments
crop
tracking
subtitles
effects
audio
branding
output


# =====================================================================
# 68. RENDER PLAN VERSION
# =====================================================================

Store:

render_plan_version
render_engine_version


# =====================================================================
# 69. WINDOWS PATH SAFETY
# =====================================================================

Create:

FFmpegPathEscaper

Support:

- drive colon
- slash conversion
- Unicode
- spaces
- brackets
- quotes
- parentheses


# =====================================================================
# 70. LARGE FFMPEG FILTERS
# =====================================================================

Avoid extremely long Windows command lines.

Use:

-filter_complex_script

or temporary filtergraph files where appropriate.


# =====================================================================
# 71. SHORT INTERNAL PATHS
# =====================================================================

Example:

C:\AIContentFactory\temp\a81f23\

Do not use video titles as working folder names.


# =====================================================================
# 72. ATOMIC FILE WRITES
# =====================================================================

Use:

output.tmp
 ↓
close
 ↓
validate
 ↓
checksum
 ↓
atomic rename
 ↓
output.mp4

Only then mark stage COMPLETE.


# =====================================================================
# 73. CHECKSUMS
# =====================================================================

Store hashes for important artifacts.

Examples:

source_hash
audio_hash
transcript_hash
render_plan_hash
output_hash


# =====================================================================
# 74. SUBTITLES
# =====================================================================

Support ASS subtitles.

Features:

- word timestamps
- karaoke highlighting
- phrase grouping
- account-specific styles
- safe zones
- readable outlines
- configurable fonts


# =====================================================================
# 75. FONT SAFETY
# =====================================================================

Check glyph coverage.

Support fallback fonts.

Do not silently render missing-glyph boxes.


# =====================================================================
# 76. PLATFORM SAFE ZONES
# =====================================================================

Safe zones are platform configuration.

Content Inspector shows overlays.


# =====================================================================
# 77. AUDIO EDITING
# =====================================================================

Apply edits to high-quality original audio.

Keep dialogue/music separate where possible.


# =====================================================================
# 78. MUSIC RIGHTS
# =====================================================================

Music assets require:

source
license
allowed platforms
attribution
restrictions


# =====================================================================
# 79. MUSIC DUCKING
# =====================================================================

Default initial speech ducking may be:

approximately -18 dB

Configurable.

Use smooth attack/release.


# =====================================================================
# 80. AUDIO NORMALIZATION
# =====================================================================

Default social mastering profile:

Integrated:
approximately -14 LUFS

True Peak:
approximately -1 dBTP

LRA:
approximately 7 LU reference where appropriate.

Not universal hard rules.


# =====================================================================
# 81. TWO-PASS LOUDNORM
# =====================================================================

For accurate mastering:

measurement pass
+
application pass


# =====================================================================
# 82. TITLE ENGINE
# =====================================================================

Generate multiple title candidates.

Potential patterns:

curiosity
problem → solution
unexpected result
question
specific value
story tension
mistake → consequence

Never fabricate claims.


# =====================================================================
# 83. THUMBNAIL ENGINE
# =====================================================================

Analyze:

- strongest visual
- subject
- expression
- contrast
- visual paradox
- relation to title

Generate multiple candidates where useful.


# =====================================================================
# 84. IMAGE GENERATOR ABSTRACTION
# =====================================================================

Do not hardcode thumbnail generation to one provider.

Support adapters.

Gemini/Nano Banana may be one adapter.


# =====================================================================
# 85. METADATA
# =====================================================================

Descriptions:

natural and useful.

Do not create keyword dumps.

Default hashtags:

3–5 relevant tags.

Do not promise hashtags can guarantee or avoid shadowbans.


# =====================================================================
# 86. BRANDING
# =====================================================================

Per Account:

- banner
- logo
- watermark
- position
- opacity
- fonts
- intro
- outro

Dashboard shows:

ACTIVE BRANDING


# =====================================================================
# 87. QUALITY GATE
# =====================================================================

Before publishing verify:

VIDEO
AUDIO
SUBTITLES
METADATA
THUMBNAIL
RIGHTS
PLATFORM CONNECTION
DUPLICATES
FILE INTEGRITY


# =====================================================================
# 88. DUPLICATE DETECTION
# =====================================================================

Use:

source ID
content hash
clip range
render hash
perceptual video similarity where useful
audio fingerprint where useful

Classify:

EXACT_DUPLICATE
NEAR_DUPLICATE
LEGITIMATE_VARIANT

Detection levels:

1. SOURCE duplicate
   Same external video/source already ingested (§26).

2. MOMENT duplicate
   Same or substantially overlapping source time range
   (§28, SOURCE time domain).

3. OUTPUT duplicate
   Same rendered artifact / checksum.

4. NEAR-DUPLICATE
   Slightly altered version of an already produced clip.

5. ACCOUNT/PUBLISH duplicate
   Same or near-identical content already published to the
   SAME PlatformConnection.

6. CROSS-PLATFORM intentional reuse
   The same approved clip published to YouTube, TikTok and
   Instagram (or to several connections of one account) can
   be intentional. It is NOT an error.

Policy must distinguish:

same account + same PlatformConnection   → duplicate, block
same content → another PlatformConnection → allowed reuse

Learning cannot disable duplicate protections (§108).


# =====================================================================
# 89. JOB STATE MACHINE
# =====================================================================

States:

QUEUED
LEASED
RUNNING
WAITING_RESOURCE
WAITING_APPROVAL
WAITING_QUOTA
PUBLISH_STATUS_UNKNOWN
RETRY_SCHEDULED
COMPLETED
FAILED
CANCELLED
DEAD_LETTER

WAITING_APPROVAL always carries a review reason (§132A).


# =====================================================================
# 90. JOB LEASE
# =====================================================================

Worker must lease job.

Store:

worker_id
lease_token
lease_acquired_at
lease_expires_at
heartbeat_at

Expired stale leases can be recovered.


# =====================================================================
# 90A. WORKER CLASSES AND SCALING
# =====================================================================

Worker classes:

CPU   media/CPU work
NET   discovery, downloads, network I/O
PUB   publishing and reconciliation
AI    AI provider calls

Initial configuration: one of each (CPU0, NET0, PUB0, AI0).

Do NOT architect around exactly one worker per class.
Each class scales independently by configuration, e.g.:

CPU: 2
NET: 4
PUB: 2
AI: 3

Workers are shared by all Content Accounts. Never clone the
application or create one worker set per Content Account.
Account identity travels with the job (§9A), not the worker.

GPU-heavy work stays governed by the GPU resource manager
and lock (§50, §51) regardless of worker counts.
On the current RTX 3060 6 GB: heavy GPU concurrency = 1
unless measured safe otherwise (§172).


# =====================================================================
# 91. IDEMPOTENCY
# =====================================================================

Examples:

download:
source + format

transcription:
audio hash + model

render:
source + TimelineMap + RenderPlan

publication:
content version + platform + account


# =====================================================================
# 92. RETRY ENGINE
# =====================================================================

Use:

exponential backoff
jitter
maximum attempts
error classification

Retry transient problems.

Do not blindly retry permanent failures.


# =====================================================================
# 93. DEAD LETTER
# =====================================================================

After retry exhaustion:

DEAD_LETTER

UI shows:

reason
stage
attempts
last error

Actions:

RETRY
EDIT
RESUME
DISCARD


# =====================================================================
# 94. BACKPRESSURE
# =====================================================================

Do not generate unlimited work.

Consider:

GPU
CPU
RAM
disk
API quota
budget
publishing capacity


# =====================================================================
# 95. SCHEDULER
# =====================================================================

Support:

manual
internal scheduler
Windows Task Scheduler
future server scheduler


# =====================================================================
# 96. WINDOWS SLEEP
# =====================================================================

If laptop slept through schedule:

support:

SKIP
QUEUE_ONE
QUEUE_ALL

Do not publish 30 overdue videos immediately by accident.


# =====================================================================
# 97. TIMEZONE
# =====================================================================

Timezone belongs to the Content Account / schedule context.

Use IANA timezone identifiers, e.g.:

Asia/Tashkent
America/New_York
Europe/Berlin
Asia/Almaty

Account timezone is user-configurable.

Do not invent timezones.

Do not assume an account uses the computer's local timezone.

Store timestamps canonically in UTC.
Display and schedule in the Content Account timezone.

Scheduler must stay safe across:

- DST transitions
- Windows sleep
- restart
- missed schedule
- timezone changes

Catch-up policies stay SKIP / QUEUE_ONE / QUEUE_ALL (§96).


# =====================================================================
# 98. PLATFORM CONNECTION
# =====================================================================

A PlatformConnection belongs to a Content Account.

Do NOT model:

YouTube   = one global account
TikTok    = one global account
Instagram = one global account

Model:

ContentAccount
    ↓
PlatformConnection[]

Example:

Gaming
 ├── YouTube   → Gaming YouTube identity
 ├── TikTok    → Gaming TikTok identity
 ├── Instagram → Gaming Instagram identity
 ├── Threads   → Gaming Threads identity
 ├── X         → Gaming X identity
 ├── Facebook  → Gaming Facebook identity
 └── VK        → Gaming VK identity

Food has its own, separate identities.

One Content Account MAY have more than one connection to the
same platform:

Gaming
 ├── YouTube-US
 └── YouTube-EU

Uniqueness is:

(ContentAccount, Platform, ConnectionIdentity)

never a globally unique Platform, and never "exactly one
connection per platform per account".

Publishing targets are explicit. A publishing job names a
specific PlatformConnection, not a platform type:

Bad:     platform = YouTube
Correct: content_account = Gaming
         platform_connection = Gaming_YouTube_US

Platform roadmap (per-account connections for at least):

YouTube
TikTok
Instagram
Threads
X
Facebook
VK

This is architecture, not a claim of integration.
Actual integrations are phase-scoped (§165).

Publisher abstraction:

YouTubePublisher
TikTokPublisher
InstagramPublisher
FuturePublisher


# =====================================================================
# 99. OAUTH
# =====================================================================

Handle:

- expiration
- refresh
- secure storage
- refresh lock
- auth failures

Avoid simultaneous refresh by several workers.

Credential ownership:

OAuth tokens and platform credentials belong to ONE
PlatformConnection. Never attach a publishing token globally
to a platform type ("YouTube").

Deleting or disabling one Content Account or PlatformConnection
never removes or invalidates credentials of another connection.

Secrets live only in the secure credential store
(Windows Credential Manager via keyring).

The database stores only safe references: credential IDs and
the metadata needed to locate the secret.

Secrets never appear in:

- frontend
- logs
- API responses
- database plaintext
- exported diagnostics
- backups (§146)


# =====================================================================
# 100. PLATFORM CAPABILITY REGISTRY
# =====================================================================

Store capabilities independently per platform:

- upload
- thumbnails
- schedules
- descriptions
- analytics
- comments
- webhooks
- limits


# =====================================================================
# 100A. PLATFORM POLICY LAYER
# =====================================================================

Keep ONE shared content pipeline.
Do NOT fork the pipeline per social platform.

Platform differences live in a policy/adapter layer.
Each platform adapter may define:

- accepted aspect ratios
- duration limits
- file limits
- codecs/containers
- metadata limits
- title rules
- description rules
- hashtag handling
- thumbnail capabilities
- rate limits
- OAuth scopes
- upload semantics
- publication status reconciliation
- scheduling support
- analytics availability
- retry behavior

Publishing flow:

canonical final content
        ↓
Platform Policy Validation
        ↓
platform-specific package
        ↓
Publisher Adapter (§98)

Capabilities (§100), render profiles (§134) and quotas (§101)
feed this layer.


# =====================================================================
# 101. API QUOTA MANAGER
# =====================================================================

Track:

rate limits
quotas
temporary failures
retry timing

Do not hardcode today's quota values permanently.

Do not bypass platform limits.


# =====================================================================
# 102. PUBLICATION UNKNOWN STATE
# =====================================================================

CRITICAL.

Example:

upload accepted remotely
↓
local connection times out
↓
system does not know final result

Set:

PUBLISH_STATUS_UNKNOWN

Do NOT immediately upload again.
Do NOT blindly upload again after a crash or timeout.

Required flow:

upload uncertain
      ↓
PUBLISH_STATUS_UNKNOWN
      ↓
reconcile with remote platform (§103)
      ↓
if found remotely:
    mark PUBLISHED
else:
    safe retry according to the platform policy (§100A)

Duplicate uploads must be prevented.


# =====================================================================
# 103. PUBLICATION RECONCILIATION
# =====================================================================

Before retrying unknown publication:

check remote state.

Use available:

remote IDs
upload session
recent publications
content identity
time window

Prevent duplicate posting.


# =====================================================================
# 104. PUBLICATION VERIFICATION
# =====================================================================

Possible states:

UPLOAD_ACCEPTED
PROCESSING
PUBLISHED
FAILED
UNKNOWN

Delete temporary files only after correct final state.


# =====================================================================
# 105. ANALYTICS
# =====================================================================

Collect only metrics actually available.

Potential:

views
likes
comments
shares
watch time
average view duration
APV
VVSA
completion
followers/subscribers gained


# =====================================================================
# 106. ANALYTICS SNAPSHOTS
# =====================================================================

Possible windows:

EARLY
DAY_1
DAY_3
DAY_7
DAY_30

Keep raw provider data where appropriate.

Analytics attribution:

Post-publication performance links back to the exact content
configuration that produced the clip (provenance, §114),
per Content Account and PlatformConnection.

Questions it must answer, e.g.:

Which hook archetype performed better?
Which subtitle style?
Which clip duration?
Which source type?
Which AI ranking combination?
Which crop mode?
Which branding/template?
Which publication time?

Later edits never overwrite historical configuration.
Use immutable / versioned references.


# =====================================================================
# 107. LEARNING ENGINE
# =====================================================================

Learning dimensions:

GLOBAL
ACCOUNT
OPTIONAL TOPIC/CATEGORY
PLATFORM
NICHE
CONTENT TYPE
LANGUAGE


Learn relationships between:

- source type
- discovery query
- hook
- duration
- subtitles
- composition
- thumbnail
- title
- posting time
- result


# =====================================================================
# 108. LEARNING SAFETY
# =====================================================================

Do not change behavior after one viral video.

Require:

minimum sample
observation period
confidence threshold

Learning may optimize:

ranking weights
preferred durations
hook styles
source preferences
template preferences
publication timing
AI routing weights where allowed

Learning cannot disable:

rights checks
content safety rules
budget ceilings
security controls
Quality Gate minimums
duplicate protections
platform safeguards


# =====================================================================
# 109. EXPERIMENT ENGINE
# =====================================================================

Support:

Variant A
Variant B

Variables:

- hook
- title
- thumbnail
- duration
- subtitles
- pacing
- composition
- publish time


# =====================================================================
# 110. EXPERIMENT VALIDITY
# =====================================================================

Classify:

NATIVE_AB_TEST
CONTROLLED_EXPERIMENT
OBSERVATIONAL_VARIANT_TEST

Do not pretend every two-post comparison is scientifically
controlled.


# =====================================================================
# 111. EXPERIMENT BIAS
# =====================================================================

Consider:

time
day
trend decay
audience changes
publication order
source differences


# =====================================================================
# 112. CONTENT LIBRARY
# =====================================================================

Display:

source
Account
discovery mode
optional topic
clip
title
thumbnail
branding
rights
version
platform
publication
analytics
cost
errors


# =====================================================================
# 113. CONTENT VERSIONING
# =====================================================================

Store:

v1
v2
v3...

Changing:

hook
crop
subtitle
title
thumbnail
banner

creates version history.


# =====================================================================
# 114. CONTENT PROVENANCE
# =====================================================================

Maintain complete lineage:

Source
→ Discovery Event
→ Audio
→ Transcript
→ AI Analysis
→ Clip
→ TimelineMap
→ Tracking
→ RenderPlan
→ Render
→ Publication
→ Analytics

Every produced clip keeps enough provenance for analytics and
Learning. Where applicable it records:

- Content Account
- source ID
- source URL / provider ID
- source timestamps
- TimelineMap version
- discovery config version
- AI provider
- AI model IDs
- prompt / version identifiers
- model role outputs
- hook strategy
- clip-selection version
- crop/composition strategy
- subtitle style/version
- branding profile/version
- template/version
- audio processing version
- render version
- Quality Gate result
- rights result
- publication targets (PlatformConnections)
- experiment / variant IDs

Without provenance, Learning cannot tell what caused
performance differences.


# =====================================================================
# 115. STORAGE ABSTRACTION
# =====================================================================

Create:

ArtifactStorage

Initial:

LocalFilesystemStorage

Future:

S3CompatibleStorage
RemoteWorkerStorage


# =====================================================================
# 115A. ARTIFACT CLASSES AND LIFECYCLE
# =====================================================================

Temporary and persistent media get explicit lifecycle policies.
Do NOT use one cleanup rule for everything.

Artifact classes:

- downloaded source
- proxy
- extracted audio
- Whisper audio
- keyframes
- analysis artifacts
- tracking artifacts
- subtitle files
- temporary render
- final render
- thumbnail
- publication assets

Each artifact class has:

- lifecycle state
- retention policy
- TTL where appropriate
- ownership / job reference
- checksum (§73)
- provenance (§114)
- safe deletion rules

Default principle:

Do not delete the original downloaded source immediately
after render. Keep required artifacts until the publication
outcome is known.

Flow:

SOURCE
→ processing
→ final render
→ upload attempted
→ remote publication reconciled
→ confirmed publication
→ configurable retention window
→ cleanup

Retention and TTL are configuration, per artifact class.


# =====================================================================
# 116. TEMP STRUCTURE
# =====================================================================

temp/
  <job_id>/
    manifest.json
    source/
    proxy/
    audio/
    transcript/
    tracking/
    render/
    output/


# =====================================================================
# 117. JOB MANIFEST
# =====================================================================

Store:

job ID
source
artifact paths
hashes
versions
stage states
ownership
timestamps


# =====================================================================
# 118. CLEANUP
# =====================================================================

Delete temp media only after:

job completion
+
publication verification
+
retry safety period

Keep:

metadata
provenance
publication IDs
analytics
audit data

Cleanup is configuration-driven, observable and safe:

- configurable TTL by artifact class (§115A)
- disk-pressure cleanup
- protected artifacts
- currently referenced artifacts
- publication / reconciliation state
- cleanup audit log

Never delete an artifact still needed by:

- an active job
- a retry
- reconciliation
- human review
- a scheduled publish
- an analytics / provenance requirement


# =====================================================================
# 119. DISK MONITOR
# =====================================================================

States:

HEALTHY
WARNING
CRITICAL

Stop large new downloads before disk fills completely.

Under disk pressure, degrade safely (pause intake, clean only
eligible artifacts per §118). Never delete required data blindly.


# =====================================================================
# 120. SQLITE
# =====================================================================

Initial DB:

SQLite

Configure:

PRAGMA journal_mode=WAL;
PRAGMA busy_timeout=5000;
PRAGMA synchronous=NORMAL;


# =====================================================================
# 121. SQLITE RULE
# =====================================================================

Never leave transactions open while performing:

AI calls
FFmpeg
download
upload
Whisper
network operations


# =====================================================================
# 122. DATABASE MIGRATIONS
# =====================================================================

Use explicit migrations.

Future PostgreSQL migration should not require rewriting
business logic.


# =====================================================================
# 123. STRUCTURED LOGGING
# =====================================================================

Every operation should correlate:

trace_id
job_id
content_id
account_id
worker_id

Never log secrets.


# =====================================================================
# 124. TELEMETRY
# =====================================================================

High-frequency data can go to rolling JSONL files.

Do not flood SQLite with GPU samples.


# =====================================================================
# 125. COST ENGINE
# =====================================================================

Track:

AI usage
image generation
GPU time
CPU time
storage
network
other provider costs

Store:

estimated
reserved
actual

Every paid AI operation is attributable to:

- Content Account
- job
- provider
- model
- AI role
- input usage
- output usage
- estimated cost
- actual cost if available
- timestamp
- latency
- success/failure

Never fabricate unknown provider costs: unknown stays unknown.


# =====================================================================
# 126. BUDGET RESERVATION
# =====================================================================

Before expensive operations:

atomically reserve budget.

Prevent two workers spending the same remaining budget.

Checking the budget alone is insufficient with parallel workers.

Flow:

check budget
      ↓
atomically reserve expected cost
      ↓
perform request
      ↓
record actual cost
      ↓
release / adjust reservation

Fallback escalation to a more expensive model
(and TIE_BREAKER, §46A) must also reserve budget first.


# =====================================================================
# 127. BUDGET LIMITS
# =====================================================================

Support:

per AI call where useful
per job
per Content Account per day
per Content Account per month
optional global daily / monthly limits
per provider
per experiment


# =====================================================================
# 128. COMMUNITY
# =====================================================================

Allowed:

- retrieve comments
- classify
- identify questions
- draft replies
- manual approval

Do NOT implement:

- fake likes
- fake comments
- fake views
- fake followers
- engagement manipulation


# =====================================================================
# 129. CONTENT SAFETY
# =====================================================================

Support Account-specific rules for:

- explicit material
- violence
- graphic content
- dangerous topics
- brand suitability
- prohibited themes

Content Safety result:

SAFE
REVIEW
BLOCK

This is NOT rights/licensing (§32). A SAFE result never
overrides UNKNOWN rights. REVIEW routes to SAFETY_REVIEW
(§132A).


# =====================================================================
# 130. LANGUAGE
# =====================================================================

Keep separate:

source_language
transcript_language
subtitle_language
metadata_language

Translated output becomes a separate content version.


# =====================================================================
# 131. CONTENT PLANNER
# =====================================================================

Views:

DAY
WEEK
MONTH

Show:

Account
Platform
Content
Status
Time


# =====================================================================
# 132. APPROVAL MODES
# =====================================================================

AUTO
REVIEW
MANUAL

Initial default:

REVIEW


# =====================================================================
# 132A. REVIEW REASONS
# =====================================================================

The approval MODE (§132) is account policy. An item that
stops for a human never sits in one generic REVIEW state:
it carries an explicit reason.

Review outcomes / reasons, e.g.:

AUTO_APPROVED
NEEDS_REVIEW
RIGHTS_REVIEW
QUALITY_REVIEW
SAFETY_REVIEW
METADATA_REVIEW
PUBLISH_REVIEW

An item awaiting review exposes:

- why it stopped
- which rule caused it
- what information is needed
- whether user approval can resolve it

UNKNOWN rights always stop in RIGHTS_REVIEW (§32, AN-5).
Rights safeguards are not bypassable by Learning or AI.


# =====================================================================
# 133. DRY RUN
# =====================================================================

Dry Run performs:

discovery
ranking
analysis
clip planning
RenderPlan
metadata
cost estimation

but does NOT publish.


# =====================================================================
# 134. PLATFORM RENDER PROFILES
# =====================================================================

Allow output profiles by platform.

Do not assume one encoded file is always optimal everywhere.


# =====================================================================
# 135. MASTER RENDER
# =====================================================================

Where useful:

MASTER RENDER
 ↓
platform transcodes

Do not repeat expensive AI/tracking work unnecessarily.


# =====================================================================
# 136. ENCODER FALLBACK
# =====================================================================

Prefer:

h264_nvenc

where appropriate.

Fallback:

libx264


# =====================================================================
# 137. FFPROBE OUTPUT VALIDATION
# =====================================================================

After render validate actual:

duration
resolution
codec
audio
timestamps

Do not trust process exit code alone.


# =====================================================================
# 138. FRAME QUALITY
# =====================================================================

Sample frames for:

black frames
freeze
crop problems
missing subject
subtitle clipping

when appropriate.


# =====================================================================
# 139. FEATURE FLAGS
# =====================================================================

Experimental functionality behind flags.

Examples:

micro_hook_v2
tracker_v2
thumbnail_engine_v2


# =====================================================================
# 140. MODEL VERSIONING
# =====================================================================

Store:

provider
model
model version if available
prompt version
settings
timestamp


# =====================================================================
# 141. AI CACHE
# =====================================================================

Cache reusable AI results by:

input hash
+
prompt version
+
model config


# =====================================================================
# 142. DEPENDENCY PINNING
# =====================================================================

Pin compatible dependencies.

Record:

Python
FFmpeg
CTranslate2
CUDA-related compatibility
frontend dependencies


# =====================================================================
# 143. THIRD-PARTY LICENSES
# =====================================================================

Track licenses of:

libraries
open-source projects
models
fonts
templates

Review before commercial deployment.


# =====================================================================
# 144. REMOTE WORKERS — FUTURE
# =====================================================================

Future workers require:

authentication
TLS
restricted credentials
signed jobs
expiring artifact URLs
checksums


# =====================================================================
# 145. APP SECURITY
# =====================================================================

Localhost V1 can be simple.

Before network/server exposure add:

authentication
authorization
CSRF protection
CORS
TLS
rate limiting


# =====================================================================
# 146. BACKUP
# =====================================================================

Back up the Factory as one coherent system:

database
configs
account definitions
schedules
branding metadata
templates
content metadata
rights evidence
analytics
experiments
model / prompt / config versions

Temporary media does not need permanent backup by default.

Secrets in Windows Credential Manager are NOT portable with a
normal project backup and are never exported into backup
archives. On a new machine, platform and AI credentials must
be connected again.


# =====================================================================
# 147. NOTIFICATIONS
# =====================================================================

Future NotificationAdapter:

Web UI
Telegram
email
desktop

Events:

- job failed
- approval needed
- quota reached
- OAuth expired
- disk critical
- GPU worker crash


# =====================================================================
# 148. KILL SWITCH
# =====================================================================

STOP ALL:

- stop scheduler
- stop new job leasing
- optionally cancel active workers
- preserve state


# =====================================================================
# 149. SAFE SHUTDOWN
# =====================================================================

Shutdown:

1. stop new leases
2. signal workers
3. wait graceful timeout
4. terminate remaining process trees
5. persist state
6. release locks


# =====================================================================
# 150. CRASH RECOVERY
# =====================================================================

At startup:

- inspect leased/running jobs
- validate workers
- reclaim stale leases
- reclaim GPU locks
- inspect temporary files
- validate artifacts
- resume safe stages


# =====================================================================
# 151. SYSTEM DOCTOR
# =====================================================================

Create doctor command.

Check:

Windows
CPU
RAM
disk
Python
Node
Git
FFmpeg
FFprobe
libass
loudnorm
silencedetect
NVENC
libx264
GPU
driver
CUDA compatibility
faster-whisper
database
ports
directories
credentials


# =====================================================================
# 152. HARDWARE CALIBRATION
# =====================================================================

Run controlled tests.

Record actual:

VRAM
RAM
CPU
speed
failures

Do not rely only on theoretical estimates.


# =====================================================================
# 153. CPU LIMITS
# =====================================================================

Do not let background media processing consume every CPU thread.

Maintain capacity for:

Windows
backend
frontend


# =====================================================================
# 154. TESTING
# =====================================================================

Implement:

UNIT
INTEGRATION
END-TO-END
FAULT-INJECTION
MEDIA GOLDEN TESTS


# =====================================================================
# 155. FAILURE TESTS
# =====================================================================

Test:

- Whisper crash
- FFmpeg crash
- GPU OOM
- network loss
- API timeout
- OAuth expiration
- disk full
- SQLite busy
- application crash
- Windows sleep
- malformed source
- upload timeout
- publication unknown state


# =====================================================================
# 156. MOCK PROVIDERS
# =====================================================================

Provide where useful:

MockAIProvider
MockPublisher
MockDownloader

Allow testing without spending money or posting real content.


# =====================================================================
# 157. PROJECT STRUCTURE
# =====================================================================

AIContentFactory/

  backend/
    api/
    core/
    config/
    database/
    migrations/
    queue/
    scheduler/
    security/
    services/

  workers/
    cpu/
    gpu/
    network/
    publishing/

  engine/
    discovery/
    ingestion/
    probe/
    proxy/
    audio/
    transcription/
    analysis/
    hooks/
    clipping/
    timeline/
    tracking/
    composition/
    subtitles/
    rendering/
    thumbnails/
    metadata/
    quality/

  providers/
    ai/
    publishing/
    download/
    storage/
    notification/

  generators/
    shorts/
    video/
    music/
    podcast/
    stream/
    image/
    story/

  analytics/
  experiments/
  learning/

  frontend/

  configs/
    accounts/
    discovery/
    platforms/
    templates/
    branding/

  assets/
    fonts/
    banners/
    templates/

  temp/
  output/
  logs/
  database/
  tests/
  docs/


# =====================================================================
# 158. INITIAL GAMING ACCOUNT
# =====================================================================

Account:

Gaming

Broad niche:

Gaming

Discovery Mode:

AUTO_DISCOVERY

Specific game:

NONE by default

Language:

English

Platforms:

YouTube
TikTok
Instagram

Daily target:

3

Approval:

REVIEW

Branding:

Enabled

Experiments:

Disabled initially


IMPORTANT:

Gaming must function without specifying GTA 6,
Minecraft or another game.


# =====================================================================
# 159. GAMING EXAMPLE
# =====================================================================

Normal daily operation:

Gaming
 ↓
AUTO_DISCOVERY
 ↓
discover popular / fast-growing / high-potential gaming content
 ↓
rank for Short potential
 ↓
analyze best sources
 ↓
generate 3 Shorts


Optional one-time request:

Gaming
 ↓
MANUAL_SEARCH
 ↓
"GTA 6"
 ↓
process only relevant GTA 6 candidates


# =====================================================================
# 160. INITIAL FOOD ACCOUNT
# =====================================================================

Account:

Food

Broad niche:

Cooking / Food

Discovery:

AUTO_DISCOVERY

Language:

English

Platforms:

YouTube
TikTok
Instagram

Daily target:

3

Approval:

REVIEW

Branding:

Enabled

Experiments:

Disabled initially


# =====================================================================
# 161. DISCOVERY UI
# =====================================================================

Example UI:

ACCOUNT:
Gaming

Discovery Mode:

● AUTO — Find best Gaming content
○ Specific Topic
○ Trend Watch
○ Manual Search

Source Types:

[x] Standard Videos
[x] Long Videos
[x] Completed Streams
[ ] Live Streams
[ ] Shorts

Freshness:

[ Last 7 days ]

Candidates:

[ 30 ]

Create:

[ 3 ] Shorts

Buttons:

SEARCH NOW
DRY RUN
START AUTOPILOT


# =====================================================================
# 162. SPECIFIC TOPIC UI
# =====================================================================

When selected:

Topic:

[GTA 6]

Duration:

○ This Run Only
○ 24 Hours
○ 7 Days
○ Until Disabled

AI Generated Search Queries:

[editable]

Negative Keywords:

[editable]

The user should not need to manually create a Category
just to temporarily search GTA 6.


# =====================================================================
# 163. COMPLETE V1 FLOW
# =====================================================================

USER / SCHEDULER
        ↓
ACCOUNT
        ↓
DISCOVERY MODE
        ↓
AUTO DISCOVERY / OPTIONAL TOPIC
        ↓
QUERY GENERATION
        ↓
SOURCE DISCOVERY
        ↓
SOURCE DEDUPLICATION
        ↓
SHORT-POTENTIAL RANKING
        ↓
RIGHTS CHECK
        ↓
MEDIA INGEST
        ↓
FFPROBE
        ↓
PROXY
        ↓
ASR AUDIO
        ↓
TRANSCRIPTION
        ↓
LONG-FORM SEGMENTATION
        ↓
MOMENT DETECTION
        ↓
CLIP RANKING
        ↓
HOOK ANALYSIS
        ↓
MICRO-HOOK
        ↓
EDIT DECISION LIST
        ↓
TIMELINE MAP
        ↓
TRACKING
        ↓
COMPOSITION
        ↓
SUBTITLES
        ↓
AUDIO EDIT
        ↓
BRANDING
        ↓
RENDER PLAN
        ↓
MASTER RENDER
        ↓
LOUDNESS NORMALIZATION
        ↓
THUMBNAIL
        ↓
TITLE / DESCRIPTION / HASHTAGS
        ↓
QUALITY GATE
        ↓
USER APPROVAL IF REQUIRED
        ↓
BUDGET / QUOTA CHECK
        ↓
PUBLISH
        ↓
PUBLICATION RECONCILIATION
        ↓
VERIFY
        ↓
CLEANUP
        ↓
ANALYTICS
        ↓
EXPERIMENTS
        ↓
LEARNING


# =====================================================================
# 164. V1 SUCCESS CRITERIA
# =====================================================================

V1 is successful when:

1. Application runs on Windows.
2. Web Control Center opens.
3. Gaming and Food Accounts exist.
4. Gaming defaults to AUTO_DISCOVERY.
5. User does NOT need to specify a game.
6. System discovers Gaming candidates.
7. System ranks candidates for Short potential.
8. User can optionally search GTA 6 manually.
9. User can optionally save specific topic profiles.
10. Source deduplication works.
11. Rights workflow works.
12. Media ingestion works.
13. FFprobe works.
14. ASR WAV is produced.
15. faster-whisper works.
16. Long videos can be segmented.
17. Moment detection works.
18. Hook engine works.
19. TimelineMap works.
20. Tracking works.
21. 9:16 composition works.
22. ASS subtitles work.
23. Audio remains synchronized.
24. Original quality audio is retained.
25. Mastering works.
26. Branding works.
27. Thumbnail works.
28. Metadata works.
29. Quality Gate works.
30. REVIEW workflow works.
31. First platform publisher works.
32. Unknown publication states reconcile safely.
33. Temp cleanup works.
34. Analytics can be collected.
35. Job recovery works.
36. GPU locks recover.
37. PID reuse is handled.
38. Worker leases recover.
39. SQLite contention is handled.
40. Duplicate publication is prevented.
41. Secrets stay out of logs.
42. Cost tracking works.


# =====================================================================
# 165. DEVELOPMENT PHASES
# =====================================================================

PHASE 1
Environment inspection + architecture.

PHASE 2
Core backend + config + DB migrations.

PHASE 3
Queue + leases + scheduler + workers.

PHASE 4
Web Control Center + Accounts + Discovery UI.

PHASE 5
Auto Discovery + Search Profiles + Source database.

PHASE 6
Media ingestion + FFprobe + Proxy + Storage.

PHASE 7
Audio + faster-whisper + TimelineMap.

PHASE 8
Moment Detection + Hook + Clip Engine.

PHASE 9
Tracking + Composition + ASS subtitles.

PHASE 10
Audio + RenderPlan + Rendering + Quality Gate.

PHASE 11
Thumbnail + Metadata + Branding.

PHASE 12
First Publisher + reconciliation.

PHASE 13
Analytics + Content Planner.

PHASE 14
Experiments + Learning.

PHASE 15
Additional platforms.

PHASE 16
Future Generator plugins.


# =====================================================================
# 166. PHASE 1 — FIRST ACTION
# =====================================================================

DO NOT MASS-CODE.

DO NOT build the complete platform.

DO NOT blindly install dependencies.

FIRST inspect the actual local computer.


# =====================================================================
# 167. ENVIRONMENT AUDIT
# =====================================================================

Inspect:

A. Windows version
B. CPU
C. RAM
D. GPU
E. VRAM
F. NVIDIA driver
G. CUDA/runtime compatibility
H. FFmpeg
I. FFprobe
J. FFmpeg filters
K. FFmpeg encoders
L. Python
M. Python environments
N. Node.js
O. npm/pnpm
P. Git
Q. SQLite
R. disk space
S. project path
T. write permissions
U. ports
V. relevant existing dependencies


# =====================================================================
# 168. VERIFY FFMPEG FEATURES
# =====================================================================

Explicitly verify:

libass
loudnorm
silencedetect
h264_nvenc
libx264

Do not assume.


# =====================================================================
# 169. PHASE 1 ARCHITECTURE REPORT
# =====================================================================

Return:

A. Environment Audit
B. Architecture Diagram
C. Process Topology
D. Technology Stack
E. Dependency Plan
F. Project Structure
G. Database Schema
H. Migration Plan
I. Account Model
J. DiscoveryProfile Model
K. AUTO_DISCOVERY Architecture
L. Specific Topic Architecture
M. SearchQueryGenerator
N. Source Deduplication
O. MomentProfile
P. Long Stream Processing
Q. Queue / Lease Architecture
R. Scheduler
S. GPU Architecture
T. GPU Lock Lifecycle
U. PID Recovery
V. Media Ingestion
W. TimelineMap
X. RenderPlan
Y. AI Providers
Z. Prompt Injection Defense
AA. Storage
AB. Publishers
AC. Publication Reconciliation
AD. Analytics
AE. Experiments
AF. Learning
AG. Cost/Budget
AH. Security
AI. Backup/Recovery
AJ. Windows Compatibility
AK. Testing
AL. Phase Roadmap
AM. Risk Matrix
AN. Questions Requiring User Approval


# =====================================================================
# 170. STOP AFTER PHASE 1
# =====================================================================

After Phase 1 report:

STOP.

Wait for explicit approval.

Do NOT begin Phase 2 automatically.


# =====================================================================
# 171. ENGINEERING PRIORITIES
# =====================================================================

Priority:

1. correctness
2. recoverability
3. data integrity
4. security
5. deterministic state
6. observability
7. modularity
8. cost control
9. content quality
10. performance

Do NOT prioritize flashy concurrency.


# =====================================================================
# 172. RTX 3060 POLICY
# =====================================================================

For 6 GB VRAM:

SERIALIZE HEAVY GPU WORKLOADS.

Only increase GPU concurrency after real hardware testing.

Scaling CPU / NET / PUB / AI workers (§90A) does not change
heavy GPU concurrency.


# =====================================================================
# 173. PLATFORM / SAFETY RULE
# =====================================================================

Never implement features whose purpose is:

- fake views
- fake likes
- fake comments
- fake followers
- engagement manipulation
- quota evasion
- DRM bypass
- authentication bypass
- platform restriction circumvention


# =====================================================================
# 174. FINAL ARCHITECTURAL RULE
# =====================================================================

The system must remain:

ONE MASTER CONTENT ENGINE

with:

CONTENT ACCOUNTS (primary tenant unit)
+
PLATFORM CONNECTIONS per account
+
DEFAULT AUTO DISCOVERY
+
OPTIONAL TOPIC FILTERS
+
OPTIONAL CATEGORIES/CAMPAIGNS
+
QUEUE
+
WORKERS
+
ARTIFACTS
+
TIMELINE MAP
+
RENDER PLAN
+
AI PROVIDERS
+
PUBLISHERS
+
ANALYTICS
+
LEARNING


# =====================================================================
# 175. FINAL INSTRUCTION TO CLAUDE CODE
# =====================================================================

Start PHASE 1 now.

Inspect the real local Windows machine and existing files first.

Do NOT mass-code.

Do NOT silently install a large dependency stack.

Do NOT assume the user must configure specific games/topics.

AUTO_DISCOVERY must be the default discovery mode.

Optional topics such as GTA 6 are additional controls,
not mandatory Account structure.

If something cannot run reliably on the current RTX 3060 6 GB
machine, explain:

1. the limitation;
2. why it exists;
3. the local fallback;
4. the future VPS/cloud solution.

Produce the complete Phase 1 architecture report.

Then STOP and wait for explicit user approval before Phase 2.