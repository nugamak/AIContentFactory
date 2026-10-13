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
(the "MASTER_SPEC v4.4"; there is no separate
MASTER_SPEC_v4.4.md file). docs/DECISIONS.md records why
important choices and deviations were made.

The Pre-Phase 5 architecture hardening (2026-10-01,
DECISIONS PRE5-*) and the approved final target
architecture (2026-10-02, DECISIONS FA-*) are merged into
the sections below. Sections with a letter suffix
(2A, 9A, 45A, ...) were added then; existing section
numbers are unchanged.

STATUS MARKERS

Most rules describe the TARGET system. A rule without a
marker binds all new code, but it does NOT claim that
today's code already does it.

Where it matters, a section or rule carries one marker:

STATUS: CURRENT
    Implemented in the repository today.

STATUS: PLANNED (Phase N)
    Scheduled in §165. Build it in that phase, not earlier.

STATUS: PLANNED (wedge slice Sn)
    Scheduled in a slice of the first wedge (§165 WEDGE,
    DECISIONS PD-SLICES). Build it in that slice, not
    earlier.

STATUS: FUTURE
    Accepted design direction with no phase yet. Do NOT
    build it until §165 and DECISIONS give it a phase.
    Provider- and platform-specific details are DESIGN
    LATER: they are settled when that provider or platform
    is integrated, without another architecture review.

A section with mixed status marks each part. "Known gap"
notes say where today's code differs from a rule.


# =====================================================================
# 1. PRODUCT VISION
# =====================================================================

Build a Web-based AI Content Factory.

FIRST PRODUCTION MODULE:

SHORTS AUTOPILOT

(production template LONG_VIDEO_TO_SHORTS of the CLIPPING
producer family, §2A)

Main objective:

Automatically discover promising source content,
identify strong short-form moments,
produce high-quality vertical content,
publish it to configured platforms,
collect real analytics,
and improve future decisions.

This is the long-term direction. Near term (DECISIONS
PD-IDENTITY, PD-WEDGE, PD-DISCOVERY) the first wedge starts
from the operator's OWN/LICENSED long-form file, not from
discovery; discovery is research and permitted-source
discovery and never an auto-publish input for UNKNOWN-rights
media.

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

Each module is a producer or a production template of the
ONE factory (§2A), never a separate engine or backend.


# =====================================================================
# 2A. PRODUCTION MODEL: ONE FACTORY, TWO PRODUCER FAMILIES
# =====================================================================

There is ONE AI Content Factory with ONE shared Factory Core.

Do NOT create independent Clipping, Generative, Character or
Viral Remake factories or backend systems.

Two producer families:

CLIPPING     content made from existing Source media
             STATUS: PLANNED (wedge slices S1-S4,
             DECISIONS PD-SLICES)

GENERATIVE   new media made with generation providers (§84A)
             STATUS: FUTURE

User-visible production templates may include:

LONG_VIDEO_TO_SHORTS    (CLIPPING; the first module, §1)
VIRAL_REMAKE            (GENERATIVE, §2B)
ORIGINAL_GENERATION
CHARACTER_SERIES        (§2D)
PRODUCT_UGC
INFORMATION_NEWS

Templates are product workflows on top of a producer family,
not separate engines. Only LONG_VIDEO_TO_SHORTS is PLANNED;
the others are FUTURE.

SHARED TAIL

Every producer uses the same tail; no producer duplicates it:

render
→ output QA: technical checks + policy axes (§87, §129A)
→ REVIEW gate: approval mode (§132) + any blocking axis
  (§132A)
→ package per platform (§100A)
→ publish (§98, §102)
→ analytics (§105, §106)
→ experiments / learning (§109, §107)

Producer-side checks (for example generation QA, §87A) run
before render. They never replace the output QA or the
REVIEW gate. UNKNOWN rights always stop at the REVIEW gate
(§32, AN-5).

RUNS

DiscoveryRun and PipelineRun stay distinct:

DiscoveryRun   one discovery/search execution (§18A).
               STATUS: CURRENT (Phase 5)

PipelineRun    one content production execution.
               STATUS: PLANNED (with the first production
               phase after Phase 5)

A PipelineRun groups: Content Account, producer family and
template, Sources, Artifacts, jobs, AI calls, generation
attempts, reviews, costs and provenance.

Every AI call, budget reservation and cost row is owned by
exactly ONE run, a DiscoveryRun or a PipelineRun (§125).
Phase 5 has DiscoveryRuns only and never creates a
placeholder PipelineRun. STATUS: CURRENT (Phase 5):
ai_calls.discovery_run_id names the run. Known gap:
ai_calls rows written before Phase 5 have no run;
migration 0005 marks them GLOBAL with the reason
"recorded before Phase 5" (§125, DECISIONS P5-LEGACY).

Producer, template, Clipping, Generative and PipelineRun are
internal words. The UI shows tasks, never architecture names
(§7).


# =====================================================================
# 2B. VIRAL AI REMAKE
# =====================================================================

STATUS: FUTURE (all of §2B). Not in Phase 5.

Viral AI Remake is a major user-visible production workflow:

producer = GENERATIVE
template = VIRAL_REMAKE

It is NOT a separate engine, backend or finance subsystem.

Two INDEPENDENT axes:

CREATIVE MODE: how far the new work moves conceptually from
the reference (closest first):

SWAP
REMAKE
INSPIRED

EXECUTION MODE: how the media is technically produced:

REPLACE        a new subject is inserted into the reference
               footage; background, camera and timing stay
ANIMATE        a new subject performs the reference motion in
               a new scene; reference pixels are not kept
GENERATE_NEW   new media generated without the reference
               footage as a media input

Typical mapping, NOT a hard rule:

SWAP     → usually REPLACE
REMAKE   → ANIMATE or GENERATE_NEW
INSPIRED → GENERATE_NEW

INSPIRED may analyse a Source or ContentPattern (§2C) without
sending the original video to the media-generation provider.

RIGHTS INHERITANCE FOR REPLACE

The rights of an execution_mode = REPLACE output are
inherited from the Source: never better than the Source's
rights status (§32) and the provider's terms.

A REPLACE run on a Source that is not OWN / LICENSED /
PARTNER is allowed only when the account setting permits it
(default OFF), and its output is UNKNOWN, so RIGHTS_REVIEW
applies (§132A, AN-5).

SWAP of third-party material is never an automatic,
general-purpose mode. Transformation never makes third-party
material owned (§33).

REMAKE PLAN

A versioned RemakePlan (production descriptor) lives inside
the PipelineRun (§2A). It is not a standalone domain
subsystem. Example contents:

content_pattern_ref
creative_mode
execution_mode

preserve:
  timing
  camera language
  pacing

change:
  character
  environment
  props
  text
  gag
  audio


# =====================================================================
# 2C. CONTENT PATTERN
# =====================================================================

STATUS: FUTURE. Not in Phase 5. Introduced with trend /
Viral Remake work. The exact schema is DEFERRED.

ContentPattern is a future first-class, VERSIONED concept:
a reusable content / format mechanism inferred from one or
more Source records.

Possible descriptive fields:

hook structure
beat structure
camera language
timing / pacing
payoff / gag structure
typical duration
evidence Source references
first / last observed
trend state


# =====================================================================
# 2D. CHARACTERS, SERIES AND EPISODES
# =====================================================================

STATUS: FUTURE (all of §2D). Not in Phase 5.

The character domain is a library inside the one Factory,
not a Character engine:

Character          a recurring identity
CharacterVersion   an IMMUTABLE snapshot of a Character
Series             world, recurring format, cast,
                   relationships and lore
ConsentRecord      consent of a real person for their
                   likeness or voice
ProviderAssetRef   a provider-side identity or asset

CharacterVersion contains or references:

- CharacterBible (this character's personality, speech,
  behaviour and identity rules)
- canonical reference Artifacts (§115A)
- identity constraints
- signature features
- movement style
- forbidden changes
- voice / style references

ConsentRecord is separate because consent is revocable and
expirable, and may be person- or voice-scoped (§129A).

ProviderAssetRef is mutable because provider-side identities
and assets can expire or change status.

Do NOT create first-class tables yet for: Wardrobe, Prop,
Location, Relationship, EpisodeFormat, ContinuityReport,
CharacterExperiment. Use Artifacts, tags, config, general QA
and Experiments until real usage proves a need.

References:

Do not hardcode an exact number of character reference
images. Keep a larger canonical reference set. A
ReferenceSelector chooses the provider/model-compatible
subset for one generation (§84A, §45C).

Episodes and shots:

An Episode is a GENERATIVE PipelineRun with an episode key.
A Shot is a stable shot-plan entry inside the run, not a
separate domain subsystem.

Prefer short controlled generations with shot planning and
optional storyboard / start frames where the selected
provider benefits from them. No universal duration is
hardcoded.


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

The local Factory stays the brain/orchestrator. A remote GPU
is an execution worker, never the main database or
application (§144).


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

Main navigation: the full catalogue of sections and the
scope of each (amended 2026-10-02, DECISIONS FA-NAV):

 1. Dashboard          whole factory
 2. Accounts           whole factory (the account list)
 3. Discovery          this account
 4. Content Library    this account
 5. Content Planner    this account
 6. Autopilot          this account
 7. Queue              whole factory, with account filter
 8. Generators         this account
 9. Analytics          this account
10. Experiments        this account
11. Learning           this account
12. Branding           this account
13. Templates          this account
14. AI Providers       whole factory
15. Connections        this account (§98), see note
16. Workers            whole factory
17. Costs              whole factory, with account filter
18. Community          this account
19. Logs               whole factory
20. Security           whole factory
21. Settings           whole factory

Connections note: until PlatformConnections exist (first
publisher phase, §165) the page shows factory-wide platform
status and sits with the whole-factory pages. It moves into
the account when connections become per account (§98).

Content Accounts in the UI:

The Accounts page and the global account selector list
every configured Content Account.

The list is rendered from the backend (config/database).
Never hardcode account names or the account list in
frontend source. The only exception is demo data labelled
DEMO (DECISIONS P4-DATA); since Phase 4.2 the Content
Library takes its account from the URL, so no page names
an account (closes the PRE5-UI gap).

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

These account sections are account-scoped and live under
the account's URL (below).

SCOPE RULES

STATUS: CURRENT (Phase 4.2, DECISIONS P42-NAV).

- Every page has one scope: THIS ACCOUNT or WHOLE FACTORY.
  The sidebar shows the two groups visibly separated
  ("this account" / "whole factory").

- Account-scoped pages live under /a/<account key>/...
  The account key is the account slug, which is IMMUTABLE
  after creation. Renaming an account changes its display
  name only, so links and bookmarks stay valid.

- Whole-factory pages live outside /a/. On them the account
  selector shows "All accounts". Pages with an account
  filter (Queue, Costs) filter inside the page.

- ONE persistent account selector. No second account
  selector inside Discovery or any other page.

- Switching account on an account page keeps the same
  sub-page when the other account has it.

- The browser may remember the last account for the next
  start. It is never the source of truth: the URL is, and
  backend services always receive the account explicitly
  (§9A).

- Queue rows show the account; the Queue has an account
  filter.

- Branding is clearly account-scoped: it shows and edits
  the selected account's branding only.

- Provider wording is neutral: AnyModel is shown as one AI
  provider, never as "the AI system" (§45).

- Users see tasks (Discover, Create, Review, Plan, Publish,
  Analyse), never internal architecture names (producer,
  pipeline, gateway, PipelineRun, §2A).

UNFINISHED SECTIONS

STATUS: CURRENT (Phase 4.2, DECISIONS P42-NAV).

- A section or account tab whose phase has not landed is
  HIDDEN from navigation by default.
- Its route is kept.
- One owner/development setting, "show upcoming", reveals
  the hidden sections.
- Sections become visible as the phases that back them land.

PHASE 5 PAGES

STATUS: CURRENT (Phase 5, DECISIONS P5-UI).

- Discovery (this account) was already visible; Phase 5
  adds profiles, runs and results to it (§161).
- AI Providers (whole factory) routes each AI role to a
  ModelRef: a provider instance plus one of its models
  (§45, §45A). The model list is grouped by instance and
  offers only registered instances (the mock instance only
  when FACTORY_AI_MOCK_ENABLED=true, DECISIONS P5-MOCK).
  The page also holds the paid AI switch (§127) and the
  YouTube Data API key and quota card (§29A). "Turn on
  with beta caps" applies USD 2 a day and USD 20 a month;
  "Turn off" keeps the saved caps. Both go through the
  audited command ai.paid.set, which only a person may run
  (§123A, DECISIONS P5-PAID).
- Costs (whole factory) and the account page show the
  per-account budget fields with a note that they are not
  enforced yet; paid AI follows the factory-wide switch.
- Autopilot stays hidden as an unfinished section. Its
  label now says "a later phase", not Phase 5 (§161).

FUTURE UI

STATUS: FUTURE.

- The Generate workspace is catalog-driven (§45C): no
  separate page per video model.
- Copilot is a right-side contextual panel, not the
  application's primary interface (§147A).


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
- AI provider framework and its configured provider
  instances (AnyModel is one, §45)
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

EXPLICIT ACCOUNT SCOPE (DECISIONS FA-SCOPE)

Account scope is explicit in backend services:

- every service call that reads or changes account data
  receives the account as an explicit argument;
- there is NO backend concept of an implicit "current
  account" (no session-wide or process-wide default);
- an operation across accounts declares explicit GLOBAL
  scope.

The UI follows the same rule through the URL (§7).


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

Search MODE (above) and DiscoveryIntent (§18A) are
independent: the mode says HOW we search, the intent says
WHY. TREND_WATCH (a mode) is not TREND_RESEARCH (an intent).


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

Never show or claim a "virality probability" (§14A).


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

In the data model this is the SourceScore kind
SHORT_POTENTIAL (§14A). Phase 5 has no download and no ASR,
so it judges from metadata only (title, description,
duration, tags), records inputs_ref = METADATA_ONLY and is
labelled "from metadata" wherever it is shown. The
moment-level features above arrive with the media phases.


# =====================================================================
# 14A. SOURCE METRICS AND SCORES
# =====================================================================

STATUS: CURRENT (Phase 5). Tables source_metric_snapshots
and source_scores (migration 0005); scorers in
discovery/ranking.py.

Raw observations and derived judgements are stored apart.

SourceMetricSnapshot: raw observed public metrics over time.

source_id
provider
observed_at
views
likes
comments
shares
provider metadata
retain_until

Every metric column is NULLABLE. NULL means "not reported"
(YouTube returns no shares; like counts can be hidden),
never 0 (§122A).

Known gap: source_metric_snapshots has no shares column.
It also stores the observing run_id and the channel's
subscriber, view and video counts at observed_at;
provider_metadata is always NULL in Phase 5
(discovery/sources.py add_snapshot).

retain_until is always set. For YouTube third-party data it
is observed_at + 30 days (§29A). A scheduled purge deletes
expired snapshots, and expired provider metadata on Source
unless it was refreshed.

Phase 5 (discovery/retention.py, maintenance.py): the
supervisor's maintenance tick enqueues the
discovery.retention job at most once an hour when
something is due; it deletes snapshots and scores and
clears Source metadata due within 24 hours
(configs/youtube.toml [retention]). The API never shows
Source metadata past its refresh_due_at, even before the
purge runs (discovery/views.py shows it as purged). Known
gap: nothing is deleted while the supervisor is stopped or
the kill switch is engaged; the next tick catches up.


SourceScore: derived metrics and judgements.

source_id
content_account_id          optional (account-specific)
SOURCE-domain time range    optional (§38)
score_kind
scorer_version
value + unit
structured reasons
inputs_ref
computed_at
expires_at

A score computed from retained provider data expires no
later than that data (expires_at <= the inputs'
retain_until) and is purged with it.

Phase 5: CHANNEL_OUTLIER and VELOCITY expire with the
snapshot written in the same transaction (observed_at +
30 days); a VELOCITY trend that used an earlier snapshot
expires no later than that snapshot. NICHE_RELEVANCE and
SHORT_POTENTIAL expire at the Source's refresh_due_at and
are deleted when the purge clears that metadata, or when a
later run finds the Source UNAVAILABLE. Every row is
written once with run_id, status (OK / INSUFFICIENT_DATA /
NOT_COMPUTED), level (HIGH / MEDIUM / LOW), reasons as
{code, params}, inputs_ref (METRICS / METADATA_ONLY),
inputs and, for the AI kinds, ai_call_id. The account
column is account_id: set for the AI kinds, NULL for the
deterministic ones. Known gap: no SOURCE-domain time range
column yet.


Initial score kinds (Phase 5):

CHANNEL_OUTLIER   deterministic, from metrics
VELOCITY          deterministic, from metrics
NICHE_RELEVANCE   AI ranking, metadata only
SHORT_POTENTIAL   AI ranking, metadata only in Phase 5
                  (inputs_ref = METADATA_ONLY, §14)

Phase 5 scorers: discovery/ranking.py, scorer_version
"ranking-v2"; thresholds and weights are config defaults
in configs/discovery_ranking.toml.

CHANNEL_OUTLIER   views / median views of the channel's
                  other recent uploads (up to 20, each at
                  least 48 h old and reporting views;
                  baselines for at most 25 channels per
                  run). Needs the video at least 24 h old
                  and at least 5 baseline uploads.
                  HIGH >= 3x, MEDIUM >= 1.5x.
VELOCITY          views per hour since upload (video at
                  least 6 h old) / the median of the same
                  rate over the channel's uploads of a
                  similar age (age / 1.5 to age x 1.5; at
                  least 3), since that rate falls as a
                  video ages. HIGH >= 3x, MEDIUM >= 1.5x.
                  A retained earlier snapshot at least
                  1 h old adds a RISING / SLOWING reason
                  only; one observation never claims a
                  trend.
NICHE_RELEVANCE,  0-100 each from one BULK_FILTER call per
SHORT_POTENTIAL   batch of 10 Sources (prompt
                  discovery.rank_metadata).
                  HIGH >= 60, MEDIUM >= 30.

Missing evidence is never guessed. A component is OK
(value, level, reasons), INSUFFICIENT_DATA (no views or
publish time, too new, no or too small channel baseline,
too few uploads of a similar age, baseline median 0) or
NOT_COMPUTED (an AI kind with no answer, with the reason
code: PAID_AI_DISABLED or another budget refusal,
NO_AI_PROVIDER, AI_FAILED, AI_OUTCOME_UNKNOWN or
AI_NOT_REPEATED). Results are ordered by
sum(weight x normalised value) over OK components / sum
of all weights (in the order above 0.3 / 0.2 / 0.3 /
0.2); a missing component counts as 0; ratios normalise
as r / (r + HIGH threshold).


RIGHTS_CONFIDENCE is REJECTED. Rights is a status plus
evidence (§32), never a numeric score.

Never show or claim a "virality probability". The UX
explains with signals instead:

channel outlier multiple
views / hour
age
niche match
why found
rights status
data provenance

Which of these may be shown for YouTube data, and how,
follows the approved YouTube policy route (§29A).

Phase 5 (as built): the Results view shows each component
as its level (HIGH / MEDIUM / LOW) or status with its
reasons (Factory codes; NICHE_RELEVANCE adds up to 3
short AI notes, shown as plain text), never the multiple,
the views per hour or the ordering value
(discovery/views.py). Showing levels with reasons fits
Route A (user decision 2026-10-11, DECISIONS P5-LEVELS,
§29A).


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
- discovery_intent (§18A; Phase 5 accepts CLIP_SOURCE only)
- version (§122A)


# =====================================================================
# 18A. DISCOVERY DATA MODEL
# =====================================================================

STATUS: CURRENT (Phase 5). Migration 0005 adds
discovery_profiles, discovery_runs, sources,
discovery_events, source_metric_snapshots, source_scores
and quota_ledger (factory/backend/database/models.py).

Chain:

DiscoveryProfile   what to look for (§18); belongs to one
                   Content Account
→ DiscoveryRun     one execution of a profile (run now,
                   scheduled run or one-time search)
→ DiscoveryEvent   "this run found this Source"; carries the
                   account
→ Source           the canonical, factory-wide record of one
                   external item

SOURCE IS FACTORY-WIDE (DECISIONS FA-SOURCE)

- Source is unique on (provider, external_id).
- Source has NO content_account_id.
- The account link is ONLY through DiscoveryEvent (and later
  PipelineRun, §2A).
- Source carries fetched_at and refresh_due_at, so provider
  retention rules can be enforced (§29A).

Two accounts that find the same video share ONE Source and
each get their own DiscoveryEvent.

DISCOVERY INTENT

DiscoveryIntent lives on DiscoveryProfile, DiscoveryRun and
DiscoveryEvent. It is NOT a property of Source.

CLIP_SOURCE         source material to clip
TREND_RESEARCH      STATUS: FUTURE
MOTION_REFERENCE    STATUS: FUTURE
SCENE_REFERENCE     STATUS: FUTURE

Phase 5 accepts CLIP_SOURCE only: a CHECK constraint on
discovery_profiles, discovery_runs and discovery_events
allows no other value; sources has no intent column.

Search mode (§11) and intent are independent.

SOURCE PROVIDER

A SourceProvider handles search and metadata only. Phase 5
implements one: YouTube (YouTube Data API, §29A).
MediaDownloader (§30) stays separate and is NOT part of
Phase 5.

Mutable discovery rows carry `version` (§122A).

Phase 5 states (CHECK constraints in models.py):

DiscoveryProfile   ACTIVE / PAUSED / ARCHIVED
DiscoveryRun       QUEUED / RUNNING / COMPLETED / FAILED /
                   CANCELLED
DiscoveryEvent     KEPT / FILTERED_OUT / UNAVAILABLE
Source             metadata_state AVAILABLE / UNAVAILABLE
                   / PURGED

The API shows a RUNNING run whose job waits for its next
attempt as WAITING_RETRY (discovery/views.py); that state
is not stored. Only an ACTIVE profile runs. ARCHIVED is
final; "Delete" in the UI archives, so runs and events stay
readable. A run is MANUAL (run now) or SCHEDULED (DAILY),
keeps the profile version and params it ran with, and at
most one run per profile is QUEUED or RUNNING. A
FILTERED_OUT event carries a Factory filter_reason code.
Phase 5 sets no rights_status but UNKNOWN (§32).

discovery_profiles, discovery_runs and sources carry
version; a profile edit with a stale version is refused
(VERSION_CONFLICT). Events, snapshots and scores are
written once and never updated. A run keeps a search
checkpoint (video IDs, positions and page tokens only, no
metadata), saved after every search call until its results
are written, so a retried attempt continues after the last
saved call: at most the one call that was out when the
worker stopped is sent again. A run whose results are
written (counts set, even for zero hits) never searches
again. Known gap:
quota_ledger rows are settled once in place (RESERVED ->
outcome) without a version column. A one-time search (§17)
does not start a DiscoveryRun in Phase 5.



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

"Campaign" always means this topic campaign (also a config
level, §22). Commercial deals use "Offer" (§128A).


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
target PlatformConnection ID (publishing jobs, §98;
STATUS: PLANNED with the first publisher phase)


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

Source is factory-wide (§18A): Source-level dedup uses
(provider, external_id) plus canonical URL normalisation.
STATUS: CURRENT (Phase 5). The other five levels of §88
stay PLANNED for later phases.

Phase 5 (discovery/sources.py): sources is UNIQUE on
(provider, external_id). The insert is ON CONFLICT DO
NOTHING followed by a read, so two runs that find the
same video at the same moment still share one Source and
each get their own DiscoveryEvent. Inside one run a video
found by several queries or pages is one DiscoveryEvent
(UNIQUE (run_id, source_id)) that lists every matching
query; a resumed run does not write its events twice.
Known gap: no Phase 5 input takes a URL. external_id is
the video ID that search.list returns and canonical_url
is built from it (https://www.youtube.com/watch?v=<id>).
The URL normaliser (normalize_youtube_id in
discovery/youtube.py) exists and is tested but no input
path calls it yet.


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

Source is factory-wide (§18A) and carries no
account-specific state. A state that is one account's
decision is recorded for that account on its DiscoveryEvent
and, later, its PipelineRun.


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

Search and metadata go through a SourceProvider (§18A);
media acquisition goes through MediaDownloader (§30).


# =====================================================================
# 29A. YOUTUBE API DATA POLICY (ROUTE A)
# =====================================================================

STATUS: CURRENT (Phase 5). Approved route: A
(DECISIONS FA-YOUTUBE, 2026-10-02). Phase 5 details:
DECISIONS P5-QUOTA, P5-FIXTURE, P5-RETAIN, P5-RANK.

Phase 5 starts on YouTube's default API quota and a
conservative retention path for third-party data. It does
NOT wait for a Google quota extension or a derived-metrics
approval.

QUOTA

- Daily search-call budget; default 100 search calls / day.
- The daily budget is allocated per DiscoveryProfile.
- A quota ledger records every call. At the limit,
  searching stops (hard stop) until the next quota day.
- Never evade quota (§173).

Phase 5 (discovery/quota.py, discovery/profiles.py): the
Factory allowance is 100 search calls per quota day
(configs/youtube.toml). Each profile has a
daily_search_allocation (default 20, 1 to 100); the
allocations of ACTIVE profiles, across all accounts, may
not add up to more than the allowance. Every request is
booked before it is sent, in one short write transaction
that refuses it at the profile's allocation, at the
allowance, after a provider quota-exceeded answer that
quota day, when its run is no longer RUNNING (a
cancelled run books nothing more), or when the caller no
longer holds the run's job lease (P5-FENCE: the job is
LEASED or RUNNING and jobs.lease_token still equals the
token the worker leased with; a reclaimed worker books
nothing more, RunStopped). A run does not start
when any bucket it needs is used up or blocked, so no
search is spent whose videos could not be read. A run with
fewer calls left than it plans (queries x pages) trims the
plan and records a warning; it stops searching once it
holds the per-run candidate limit. The ledger itself:
§101.


RETENTION

Third-party data = YouTube API data about content the
Factory does not own.

- Stored third-party data is refreshed or deleted within
  30 days: snapshots get retain_until = observed_at +
  30 days (§14A); Source provider metadata gets
  refresh_due_at (§18A).
- A scheduled retention job refreshes or deletes data at
  retain_until / refresh_due_at.
- Scores computed from that data expire and are purged with
  it (§14A).

Phase 5 (discovery/retention.py, DECISIONS P5-RETAIN):
the job deletes and never refreshes, since a refresh
would spend quota on data nobody asked for; a later run
that finds the same video refreshes it. The supervisor's
maintenance tick (every 60 s by default) enqueues the CPU
job discovery.retention, at most once an hour, when
anything is due within purge_margin_hours (24), so data
is deleted up to a day before its 30 days end.
The CLI "factory discovery retention [--dry-run]" runs
it by hand.
Purged: snapshots at retain_until; scores at expires_at
(an AI score at its Source's refresh_due_at); the Source
metadata and its licence evidence at refresh_due_at (the
row stays, marked PURGED). Kept: Source identity
(provider, video ID, canonical URL, first_seen_at) and
rights status, runs, events (with the profile's own
query text), the quota ledger and ai_calls (hashes and
usage, no prompt or answer text). Each batch that changes
rows writes its audit row in the same transaction.
The API shows no Source metadata past refresh_due_at and
no snapshot or score past its date, even before the purge
runs (discovery/views.py).
Known gap: the purge runs only from the supervisor tick,
so nothing is deleted while "factory supervise" is not
running or the kill switch is engaged; the 24-hour margin
covers shorter stops.


DERIVED METRICS

- Derived YouTube scores (CHANNEL_OUTLIER, VELOCITY and the
  AI ranking scores over YouTube data) may be computed and
  used for INTERNAL ranking where the policy permits.
- User-visible use follows the approved route. Route A: the
  UI shows raw public metrics as reported (with provider and
  observed time) plus the non-numeric "why found", rights
  status and data provenance. Derived scores are not shown
  as values: they order the results and appear only as
  coarse levels with reasons (user decision 2026-10-11,
  DECISIONS P5-LEVELS).

Phase 5 (discovery/views.py, Results tab): counts as
reported, a hidden count shown as hidden (never 0), with
"YouTube" and the observed time; why found (matched
queries, page, position); rights status; a test-fixture
badge on fixture runs. Component values and inputs never
reach the API; the weighted ordering value only sorts the
list (configs/discovery_ranking.toml, ranking-v2).
The Results view also shows each component's level (HIGH,
MEDIUM, LOW, not enough data or not computed) and its
reasons, including up to three short AI notes for
NICHE_RELEVANCE (DECISIONS P5-RANK). The user decided on
2026-10-11 that this fits Route A (DECISIONS P5-LEVELS): a
level is not a derived score shown as a value. No number,
multiple, rate, ordering value or probability is shown.


Changing the route (Route B: apply to Google for a quota
extension and derived-metrics approval) needs a new
DECISIONS entry first.

The YouTube API key lives in Windows Credential Manager
(§99): "factory youtube set-key". It travels only in the
X-Goog-Api-Key header, never in a URL
(discovery/youtube.py). Known gap: when the
YOUTUBE_API_KEY environment variable is set, it is used
instead of the stored key (ai/providers.py
read_credential, as for ANYMODEL_API_KEY).


# =====================================================================
# 30. MEDIA DOWNLOADER ABSTRACTION
# =====================================================================

STATUS: PLANNED. Not in Phase 5. The first wedge ingests
local files only; yt-dlp and any third-party download are
deferred (DECISIONS PD-YTDLP).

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

UNKNOWN content is never published (DECISIONS
PD-RIGHTSREVIEW). RIGHTS_REVIEW (§132A) resolves rights; it
is not an override: a person establishes an allowed
non-UNKNOWN rights state, e.g. OWN, LICENSED, PUBLIC_DOMAIN,
CREATIVE_COMMONS or PARTNER, and records the evidence /
attestation; until then publication stays
blocked. Bulk approval never resolves rights or consent.

Attestation contents (DECISIONS PD-RIGHTSEVIDENCE): a basis
is required for every non-UNKNOWN state; an external
evidence reference / note is required for LICENSED,
PUBLIC_DOMAIN, CREATIVE_COMMONS and PARTNER and optional for
OWN. UNKNOWN stays unresolved and publication-blocked.

Rights status is NOT content safety (§129).
A content-safety result of SAFE never overrides UNKNOWN rights.
Neither Learning nor AI can bypass rights safeguards.

Rights is a status plus evidence, never a numeric score
(§14A), and one independent policy axis (§129A).

Availability, searchability or transformation never imply
ownership or commercial reuse rights (§33).

Rights information should include when available:

- source URL
- license
- permission evidence
- attribution requirements

Phase 5 stores the provider-reported licence and provenance
as evidence only. The default rights status is UNKNOWN;
nothing in Phase 5 sets OWN or LICENSED (§165).
STATUS: CURRENT (Phase 5): Source.rights_evidence records
the reported licence ("youtube" or "creativeCommon"), the
source URL and the observed time, marked
PROVIDER_REPORTED_LICENCE (discovery/sources.py). No code
path sets a status other than UNKNOWN; a creativeCommon
licence stays UNKNOWN too. Known gap: no attribution
requirements or permission evidence are recorded, and the
licence evidence is third-party data, purged with the
Source metadata at refresh_due_at (§29A); the canonical
URL and the UNKNOWN status stay.

REPLACE outputs inherit the Source's rights and are never
better than them (§2B).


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

The same holds for AI transformation (remake, REPLACE,
ANIMATE, §2B).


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

STATUS: CURRENT (Phase 5).

Chat/LLM calls use ONE provider-neutral path
(DECISIONS FA-CHAT):

AIRole
→ Factory RoleRouter
→ ModelRef(provider_id, model_id)
→ ProviderRegistry
→ ChatModelProvider

The Factory owns the logical AIRoles (§45A). Pipeline code
asks for an AI ROLE, never a model or a provider.

ModelRef is OPAQUE: provider_id names a configured provider
instance; model_id is that provider's own model ID. Do not
impose a vendor/model syntax globally.

AnyModel (OpenAI-compatible) is the first production
provider instance (DECISIONS P41-GW). It is ONE provider
instance, not the AI subsystem.

Possible ChatModelProvider implementations:

OpenAI-compatible gateway (AnyModel; later others)
OpenAI direct
Anthropic native
Gemini native
local OpenAI-compatible runtime
MockAIProvider (§156)

Provider instances are configuration. No provider is
mandatory unless required.

The request/response contract is §45B; the model catalog is
§45C.

Known gap (ai/providers.py, ai/registry.py): only two
provider kinds exist: openai_compatible (AnyModelProvider,
instance "anymodel") and mock (MockAIProvider, registered
only when the ai_mock_enabled setting is on: off by
default, on in tests, CI and e2e). AnyModelProvider reads
its key under the fixed ID "anymodel", not under its
instance ID. The Providers page and `factory ai status`
build the AnyModel status from the Phase 4.1 AIProvider
class directly, not through the registry.


# =====================================================================
# 45A. AI ROLE ROUTING AND BENCHMARK
# =====================================================================

Roles and initial routing (configs/ai_routing.toml;
STATUS: CURRENT, Phase 4.1):

BULK_FILTER       → ds/deepseek-v4-flash
SECOND_FILTER     → qwen/qwen3.8-max
PRIMARY_ANALYSIS  → ag/gemini-3.7-flash-high
FINAL_REVIEW      → cx/gpt-6-luna
TIE_BREAKER       → cc/claude-sonnet-5
VISION_ANALYSIS   → glm/glm-4.6v
CONTENT_SAFETY    → am/nemotron-3.5-content-safety

In ModelRef terms (§45) each entry is
(anymodel, <AnyModel model ID>).

CLIP_SELECTION (DECISIONS PD-CLIPSELECTION; STATUS: PLANNED,
wedge slice S1, optional AI-ranking path): ranks clip
candidates. The deterministic S1 path never needs it. A
paid CLIP_SELECTION request needs, before the first paid
request, an estimate from the actual AI input, a verified
catalog price, the ai.paid sub-cap and an explicit person
approval; otherwise ranking is deterministic. Not enabled
before the ai_calls PIPELINE_RUN owner / fencing fix is
tested.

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

ROUTING AND FALLBACK (STATUS: CURRENT, Phase 5)

Routing per role = one primary ModelRef + ordered
fallbacks.

- Fall back ONLY after a definite failure: rejected
  request, rate limit, provider unavailable.
- NEVER fall back after OUTCOME_UNKNOWN (§91A): an
  ambiguous paid call could be paid twice. Reconcile first.
- Every fallback ModelRef passes the same capability check
  as the primary when the route is saved.
- The served ModelRef is recorded on the call (§140).
- Every fallback reserves budget first (§126).

Dynamic cheapest/fastest routing waits for benchmark
evidence (above).

Routing changes are audited mutations (§123A), since Phase
4.2 (DECISIONS P42-AUDIT). Known gap: the routing state has
no version yet.

Known gap (Phase 5, ai/roles.py): fallbacks come only from
[fallbacks] in configs/ai_routing.toml (empty by default);
the Control Center and `factory ai route` change only a
role's primary. The capability check runs when the file is
loaded and when a primary override is saved, and only for
models in the catalog (§45C): an uncatalogued ModelRef is
accepted without it.


# =====================================================================
# 45B. CHAT MODEL CONTRACT
# =====================================================================

STATUS: CURRENT (Phase 5).

The first real ChatModelProvider request/response design
reserves tool calling now, although Copilot comes later.
This avoids building a second provider stack later.

Request may carry:

- messages
- structured-output requirement (a JSON schema)
- tools

Response normalizes:

- text
- structured result
- tool calls
- usage
- provider / model metadata (incl. the served model when
  reported)

The Factory validates every structured result against the
requested schema itself (§47). Provider-side strict mode is
an optimisation only. A schema failure is a normal error
that the role's retry / fallback policy handles (§45A).

Reserving the tools slot does NOT mean building Copilot in
Phase 5 (§147A).

SDK automatic retries are OFF for paid calls; the Factory
owns retries (§91A).

Phase 5 uses no vendor SDK: the AnyModel adapter
(ai/providers.py) sends one httpx POST per call, with
transport retries=0 and no redirects. Every Phase 5
provider refuses a request that carries tools
(DEFINITE_FAILURE, UNSUPPORTED).

Known gap (ai/contract.py, ai/calls.py): ChatResult has no
structured-result field; ChatRunner parses the text with
the Factory's own schema (ai/schemas.py) and returns the
validated value. There is no retry policy yet: ChatRunner
tries each ModelRef of the route once, so a schema failure
goes to the next fallback, or ends the call when the route
has none (the default).


# =====================================================================
# 45C. MODEL CATALOG
# =====================================================================

STATUS: CURRENT (Phase 5: chat-model entries only).
Media-model entries: FUTURE (added with the first media
provider, §84A).

The Model Catalog is a small, VERSIONED CONFIG FILE in the
repository, extending today's routing/models config
(configs/ai_routing.toml). It is NOT database tables and NOT
a ModelRegistry subsystem.

An entry is keyed by ModelRef and may hold:

provider_id
model_id
status
verified_on
shutdown_date
task_types
capabilities
supported inputs and caps
mutual exclusions
durations
resolutions
aspect ratios
audio capabilities
allowed provider-specific fields
pricing reference
rights-profile reference

Do not falsely normalize provider-specific concepts such as
Pro / Fast / Turbo tiers, safety parameters, pricing units
or quality tiers. Keep them provider-specific where needed.

The catalog feeds: ModelRef validation, role capability
checks (§45A), media-input validation (§84A) and the pricing
reference for budget estimates (§126).

Known gap (ai/roles.py): an entry holds label,
capabilities, structured_output, context_tokens,
max_output_tokens, status (active | deprecated), options
and an optional price (integer micros per million input /
output tokens, ISO 4217 currency, source); other keys are
rejected. status and the token limits are stored but not
enforced; the API carries status only and neither the UI
nor the CLI shows status or the token limits. A model that is not in the catalog can still be
routed, without a capability check; on a paid provider it
cannot be called, since no budget can be reserved without
a price (PRICE_UNKNOWN). The committed file prices only the
mock model, so a paid AnyModel call needs a price entry
first.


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

STATUS: PLANNED (a later phase; DECISIONS P5-RANK). Known
gap: Phase 5
ranking (discovery/ranking.py) asks one role, BULK_FILTER,
once per batch of candidates (batch_size in
configs/discovery_ranking.toml, 10); there is no second
opinion, no consensus and no TIE_BREAKER call.
factory/backend/ai/consensus.py is still not run (only
tests import it) and holds only a score-gap default and
fixed funnel sizes (DECISIONS PRE5-CONSENSUS). The
[weights] in configs/discovery_ranking.toml weigh the four
Discovery score components (§14A), not models.


# =====================================================================
# 47. AI RESPONSE VALIDATION
# =====================================================================

Require structured output.

Use typed schemas.

Never trust malformed LLM JSON.

Never directly execute shell commands produced by an LLM.

The Factory validates every structured result against the
requested schema itself, whatever the provider claims to
enforce (§45B).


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

External content is always UNTRUSTED DATA.

Output of a model that consumed untrusted input is ALSO
untrusted data. It can never directly become:

- a URL to fetch
- a shell command
- a file path
- a tool name
- a policy decision
- a rights decision

LLMs never invent or directly output final commercial URLs
or promo codes (§128A).

The primary defence is capability limitation (what code lets
model output do), not an injection classifier.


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
# 78A. AUDIO PLAN
# =====================================================================

STATUS: FUTURE.

A production uses an AudioPlan concept. Possible audio
sources:

ORIGINAL_REFERENCE
PLATFORM_AUDIO
GENERATED_MUSIC
LICENSED_AUDIO
CUSTOM_SFX

Platform-specific trending audio may be added in the
platform package (§100A) rather than baked into the
canonical master video (§135).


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

Image generation adapters are MediaGenerationProvider
implementations (§84A). There is no separate
ImageGenerationProvider interface.


# =====================================================================
# 84A. MEDIA GENERATION PROVIDER
# =====================================================================

STATUS: FUTURE. Not in Phase 5.

ONE MediaGenerationProvider abstraction (DECISIONS
FA-FUTURE).

Do NOT create separate generic interfaces for:

ImageGenerationProvider
VideoGenerationProvider
AvatarProvider
PerformanceTransferProvider

Task types / capabilities may include:

GENERATE
EDIT
EXTEND
PERFORMANCE_TRANSFER
AVATAR
LIP_SYNC

A separate SpeechProvider is introduced only if real TTS
needs (streaming, phoneme timings, realtime synthesis,
pronunciation control) justify it.

PROVIDER-NEUTRAL MEDIA INPUT

kind   IMAGE | VIDEO | AUDIO
role   FIRST_FRAME | LAST_FRAME | SOURCE | REFERENCE
hint   SUBJECT | STYLE | MOTION | CAMERA | VOICE

Each input references exactly ONE of:

artifact_id             a Factory Artifact (§115A)
provider_asset_ref_id   a ProviderAssetRef (§2D)

The provider adapter validates the (kind, role, hint) set
against the model's Model Catalog entry (§45C) before
submission.

Factory-level ArtifactUse (§115A) stays separate from these
provider-level input roles.

Every paid submission follows the remote side-effect
pattern (§91A) from the first paid call.

ComfyUI, or a manually provisioned remote GPU worker
(e.g. ComfyUI/Wan), may later be ONE MediaGenerationProvider
implementation behind an HTTP/process boundary (§144). A
WorkflowBackend is NOT a Factory-core abstraction.


# =====================================================================
# 84B. LOCAL MODELS AND WORKFLOW RECIPES
# =====================================================================

STATUS: FUTURE.

For local / open models keep a manifest entry:

id
version
source
sha256
size
VRAM
quantization
code licence
weights licence
dataset licence where relevant
commercial-use status

For reproducibility store WorkflowRecipe provenance with
each generation:

workflow hash
required models and their hashes
custom-node versions
preprocessors
licence closure

Commercial safety evaluates the FULL WorkflowRecipe
dependency closure, not only the headline model licence
(§143).

Do not build a general Workflow Registry subsystem.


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

This is the output QA of the shared tail (§2A): technical
checks plus the independent policy axes (§129A). Items that
fail or need a person stop at the REVIEW gate with an
explicit reason (§132A).


# =====================================================================
# 87A. GENERATION QA
# =====================================================================

STATUS: FUTURE.

Producer-side QA for generated media runs before render. It
never replaces the output QA (§87).

Do not use one averaged magic QA score. Track individual
findings:

identity
face
body
wardrobe
hands / anatomy
motion
lip sync
temporal consistency
unexpected text
watermarks / logos
visual artifacts

Outcome:

ACCEPT
REGENERATE
HUMAN_REVIEW
BLOCK

A hard failure cannot be hidden by a high average.

Automatic regeneration is bounded by attempt limit, budget
(§126) and fixability. No infinite regeneration loop.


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
   (SOURCE time domain, §38; used ranges, §28).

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

STATUS: level 1 (SOURCE) CURRENT (Phase 5, §26); levels 2-6
PLANNED for the phases that produce and publish clips.
Known gap: level 1 is the Source dedup at discovery time
(one Source per provider and external ID); no
EXACT_DUPLICATE / NEAR_DUPLICATE / LEGITIMATE_VARIANT
class is recorded yet, and content hashes wait for media
ingestion (§30, wedge slice S1).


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
STATUS: PLANNED (with the first REVIEW workflow). Known gap:
the jobs table has no reason field yet.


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

Initial configuration: ONE worker per class. Their slot
names are CPU0, NET0, PUB0 and AI0 (the first slot of each
class, numbered from 0). STATUS: CURRENT. Known gap: the
settings cap the counts at CPU 4, NET 2, PUB 1, AI 2; raise
the caps in the phase that needs more (DECISIONS
PRE5-WORKERS).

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
# 91A. PAID AND SIDE-EFFECTING REMOTE CALLS
# =====================================================================

STATUS: CURRENT (Phase 5) for paid AI calls (ai/calls.py).
PLANNED for every later paid or side-effecting provider,
from its first call.

General pattern for any remote call that costs money or
changes remote state (paid AI, media generation, uploads):

persist intent / budget reservation (§126)
→ SUBMITTING
→ ONE controlled network submission

If the outcome is ambiguous (timeout, connection lost after
sending, crash):

OUTCOME_UNKNOWN
→ reconcile with the provider
→ retry only when known safe

Never fall back to another model or provider after
OUTCOME_UNKNOWN (§45A).

Disable SDK automatic retries for paid mutations where a
retry could create a duplicate paid job or action. The
Factory owns retries (§92).

PUBLISH_STATUS_UNKNOWN (§102) is this pattern applied to
publishing.

Phase 5 AI calls (ai/calls.py): the reservation is the
ai_calls row, inserted as RESERVED in the BEGIN IMMEDIATE
transaction that checks, for a paid provider, the paid-AI
switch, the price and the caps; then SUBMITTING; then one
POST; then SUCCESS, DEFINITE_FAILURE or OUTCOME_UNKNOWN.
OUTCOME_UNKNOWN = a timeout or broken connection after
sending, HTTP 5xx other than 503 / 529, or an adapter
error; a connection never made is a DEFINITE_FAILURE.
After OUTCOME_UNKNOWN nothing is retried and nothing falls
back; the Discovery run stops its AI ranking
(AI_OUTCOME_UNKNOWN) and the row keeps holding its
reservation.

A worker that stops mid-call leaves its row RESERVED or
SUBMITTING. The run's next attempt, its failure, its
cancellation, or the maintenance check that closes runs
whose job ended settles them (settle_interrupted): RESERVED was never sent and is
released (DEFINITE_FAILURE, NOT_SENT); SUBMITTING may have
run and billed, so it becomes OUTCOME_UNKNOWN (INTERRUPTED)
and keeps holding its estimate. A row settled meanwhile is
never submitted by its old worker (CallSuperseded). A run
that is no longer RUNNING (cancelled, failed, finished)
gets no new reservation and no submission: both
transactions check the run's state, so a cancel also
stops a fallback (OwnerStopped). Under P5-FENCE both
transactions also check that the caller still holds the
run's job lease (the job is LEASED or RUNNING and
jobs.lease_token equals the token the worker leased
with); a worker whose job was reclaimed gets no new
reservation and no submission either (OwnerStopped), and
a claim refused this way releases its reservation
(NOT_SENT). This only stops new work: recording the
outcome of a request already sent is not fenced, and an
OUTCOME_UNKNOWN row is still never retried and never
falls back. Each
row carries the subject_key of the batch it judged; a run
never sends again a batch whose call may have run
(SUBMITTING, SUCCESS, OUTCOME_UNKNOWN, or an answer that
failed the schema): those Sources get NOT_COMPUTED
(AI_NOT_REPEATED). AI scores are stored per batch, as each
answer passes the schema.

Known gap: there is no reconciliation with the provider
yet; an OUTCOME_UNKNOWN row stays so. Only calls owned by
a DiscoveryRun are settled; a GLOBAL call left RESERVED or
SUBMITTING keeps its hold.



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

Publishing always goes through a typed Publisher
implementation under one specific PlatformConnection.
The first Publisher is direct, official YouTube publishing.
An external service such as Postiz may later become an
optional Publisher backend (deferred, §173A); its MCP is
never a production publishing path (§147C).

STATUS: PLANNED (first publisher phase, §165). Known gap:
there is no PlatformConnection table yet; the account
config key `platforms` is a target-platform preference, and
the Connections page shows one status per platform.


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

The first quota ledger is the YouTube search-call ledger
(§29A). STATUS: CURRENT (Phase 5): table quota_ledger
(discovery/quota.py, migration 0005) books every YouTube
request (search, videos, channels, playlistItems) before
it is sent and settles it as OK, ERROR, QUOTA_EXCEEDED or
NOT_SENT. Every outcome but NOT_SENT counts (a failed
request may still be charged), and so does a row that a
crash leaves RESERVED. Buckets, unit costs and Factory
allowances are versioned config in configs/youtube.toml
(facts_version youtube-quota-2026-06-01): SEARCH, 100
calls a day, 1 per search.list; DEFAULT, 10,000 units, 1
per videos, channels or playlistItems request. A Factory
allowance can never exceed Google's default. The quota
day is Google's (America/Los_Angeles), not the account's
time zone. A provider quota-exceeded answer blocks that
bucket until the quota day ends. Fixture runs (DECISIONS
P5-FIXTURE) are booked too, as credential FIXTURE, and
count against the same allowance and allocations.
A retried run resumes from its search checkpoint (§18A):
a search call that finished is never spent twice; only
the one call that was out when a worker stopped may be.
Known gap: only YouTube has a ledger, and rate limits,
temporary failures and retry timing are not tracked per
provider: a 429 or 5xx answer either retries the run
through the job queue's backoff (3 attempts) or ends its
search early with a warning; Retry-After is not read.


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

Do NOT upload again immediately or blindly after a crash or
timeout.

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

Raw metric snapshots stay separate from derived analysis.
Missing values stay UNKNOWN, never silently 0 (§122A).
Platform revenue estimates are analytics snapshots, not
money records (§128A).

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

Learning cannot disable or bypass:

rights checks
content safety rules
budget ceilings
security controls
Quality Gate minimums
duplicate protections
platform safeguards
AI disclosure (§129A)
commercial disclosure (§129A)
human review gates (§132A)
consent / likeness (§129A)
offer eligibility (§128A)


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

Classify every piece of learning evidence:

OBSERVATIONAL           ordinary published performance
CONTROLLED_EXPERIMENT   a Factory-run controlled comparison
NATIVE_AB_TEST          a platform's own A/B test

Do not pretend every two-post comparison is scientifically
controlled. No causal claims from OBSERVATIONAL evidence.

(OBSERVATIONAL replaces the earlier name
OBSERVATIONAL_VARIANT_TEST, DECISIONS FA-EVIDENCE.)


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

AI call provenance is §140. Generative output also records
producer / template, CharacterVersion and WorkflowRecipe
provenance (§2D, §84B; FUTURE). AI disclosure is derived
from this provenance (§129A).

STATUS: PLANNED (from the first produced clip).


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
- generated media (FUTURE, §84A)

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

STATUS: PLANNED (wedge slice S1, DECISIONS PD-SLICES,
PD-PERSIST).

MEDIA DATA VOCABULARY (DECISIONS FA-VOCAB)

Use ONLY:

Source        an external item found by discovery (§18A)
Artifact      a file / media object the Factory holds
              (the downloaded file of a Source is an
              Artifact of class "downloaded source")
ArtifactUse   how one Artifact is used in one run

Do NOT create competing generic synonyms:

Asset
MediaAsset
ReferenceAsset

ArtifactUse examples:

CONTENT_SOURCE
MOTION_REFERENCE
STYLE_REFERENCE
CHARACTER_REFERENCE
SCENE_REFERENCE
AUDIO_REFERENCE

Proxy, generated and final are Artifact classes / lifecycle
states, never ArtifactUse values. ArtifactUse is not a
provider input role (§84A).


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
# 122A. DATA CONVENTIONS
# =====================================================================

Binding on all new code and schema (DECISIONS FA-MUTATION,
FA-MONEY).

UNKNOWN IS NOT ZERO

NULL means unknown / not reported. 0 means a known zero.
Never store, aggregate or display an unknown value as 0:
metrics, costs, revenue, quotas, budgets. The UI shows an
unknown value as unknown or "—" (DECISIONS P41-PAID).

VERSIONED MUTABLE OBJECTS

Every NEW mutable domain object has an integer `version`.
An update states the version it expects; a mismatch fails
(optimistic concurrency) and never silently overwrites.

PUBLIC READ DTOS

API responses and the UI read typed public DTOs, never
database rows directly. DTOs never carry secrets (§99).

Also: explicit account scope (§9A), one mutation path
(§123A), Money (§125A), UTC timestamps (§97), declared time
domains (§38).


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
# 123A. ONE MUTATION PATH AND AUDIT
# =====================================================================

Binding on all new code (DECISIONS FA-MUTATION).

Every domain-state mutation goes through a named backend
service command. The UI and the API never write state
another way and hold no second business-logic path.

AUDITED COMMANDS

Every mutation caused by:

- a person (UI, CLI)
- Copilot, through an applied ChangeProposal (§147B)
- an MCP client, through an applied ChangeProposal (§147C)
- a policy decision

including configuration, AI routing (§45A), budget and
settings changes. Each writes an audit_log row (actor,
action, target, detail) in the same transaction as the
change.

NOT AUDITED

Mechanical worker transitions (lease, heartbeat, retry,
progress). They go through the queue's own state functions
and are recorded with the job (§89, §90), not in the audit
table.

TYPED ACTOR

Every audited mutation records a typed actor string that
fits the existing audit_log.actor column:

ui, cli, user:<id>         a person
scheduler                  the scheduler
worker:<class>             a worker class
learning                   the Learning Engine
policy:<rule>              a policy decision
seed                       configuration seeding
copilot:<session id>       Copilot (FUTURE)
mcp-client:<name>          an MCP client (FUTURE)

AI routing changes are audited commands since Phase 4.2
(STATUS: CURRENT): set_role_model (factory/backend/ai/roles.py)
and set_routing_mode write the change and its audit_log row
in one transaction (DECISIONS P42-AUDIT). Known gap: the
routing state has no version yet.

PHASE 5 AUDITED COMMANDS

STATUS: CURRENT (Phase 5). Each writes its audit_log row in
the same transaction as the change. Modules are under
factory/backend/:

discovery.profile.create   discovery/profiles.py
                           create_profile
discovery.profile.update   update_profile: name, params,
                           pause, archive (there is no
                           delete); checks expected_version
discovery.run.start        discovery/runs.py start_run, with
                           its job (actor ui or scheduler)
discovery.run.cancel       cancel_run
ai.paid.set                ai/budget.py set_paid_ai: paid AI
                           switch and caps. Only a person
                           (ui, cli or user:<name>); any
                           other actor (scheduler, policy,
                           Copilot, MCP client) is refused
ai.role_model.set          ai/roles.py set_role_model, since
                           Phase 5 with the provider
                           instance (from_provider /
                           to_provider in detail; ui, cli)
discovery.retention.purge  discovery/retention.py purge
                           (policy:retention, or cli): one
                           row per batch that changed rows,
                           in that batch's transaction; the
                           rows of one purge share a purge_id

Not audited (worker transitions, recorded on the run, its
job and the quota ledger): a run's state changes, the
Sources, metric snapshots and scores it writes, quota
bookings, settling a stopped worker's AI calls, and
runs.reconcile closing runs whose job ended.

Known gap: the paid AI policy has no version either.
set_paid_ai and set_role_model take no expected version;
the last write wins.

Known gap: still not audited: the kill switch
(jobs/control.py set_kill_switch), UI preferences (written
by the PUT /api/ui/preferences route itself, not by a
service command), and API key set / clear (factory ai and
factory youtube set-key / clear-key, which touch only
Windows Credential Manager).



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

- its owning run (below)
- Content Account
- job, where one exists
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

STATUS: CURRENT (Phase 5) for AI calls: each ai_calls row
stores every item above (the outcome as state, success and
error_class). The actual cost is the reported token usage
times the configured catalog price (ai/calls.py
actual_cost); it stays NULL when either is missing.
Known gap: only AI usage is tracked. Image generation,
GPU, CPU, storage, network and other provider costs have
no cost rows yet. "Reserved" is not a separate stored
value: a call that still holds its reservation holds its
estimated cost (§126).

OWNING RUN (DECISIONS FA-RUNOWNER)

Every AI call, budget reservation and cost row references
exactly ONE owning run:

discovery_run_id   (Phase 5)
pipeline_run_id    (later production phases, §2A)

Both columns are nullable and a check constraint requires
exactly one. The only exception is an explicit GLOBAL /
system case, allowed for maintenance calls only and always
carrying a reason. content_account_id is always stored on
run-owned rows. Phase 5 never invents a placeholder
PipelineRun.

STATUS: CURRENT (Phase 5, migration 0005) for ai_calls,
which in Phase 5 is also the budget reservation and the
cost row (§126). Known gap: there is no pipeline_run_id
column yet. The check constraint ck_ai_calls_one_owner
uses owner_scope instead: DISCOVERY_RUN (discovery_run_id
and account_id set, no reason) or GLOBAL (no run,
global_reason set). The account is the existing
account_id column. CallOwner (ai/calls.py) accepts any
non-blank GLOBAL reason; no Phase 5 code path makes a
GLOBAL call. Rows written before Phase 5 became GLOBAL
with the reason "recorded before Phase 5" (DECISIONS
P5-LEGACY).

All amounts use the Money representation (§125A).
ai_calls stores its costs as Money since Phase 4.2
(migration 0004, DECISIONS P42-MONEY).


# =====================================================================
# 125A. MONEY
# =====================================================================

Binding on every new money field (DECISIONS FA-MONEY).
STATUS: CURRENT for ai_calls (Phase 4.2, migration 0004)
and for the paid-AI caps (Phase 5, §127), stored as USD
micros in system_state "ai.paid" (ai/budget.py).
Known gap: the account budget fields ([budgets]
per_job_usd, daily_usd, monthly_usd; BudgetSection in
factory/backend/config/models.py) are still float USD in
config. Phase 5 did not move them to Money and no code
enforces them (DECISIONS P5-PAID); the Costs and account
pages show them with a note that they are not enforced
yet.

Canonical money value:

amount_micros   int64 (1 unit of currency = 1,000,000 micros)
currency        ISO 4217 code (e.g. USD)

for every cost, budget, reservation, estimate and revenue
amount. Never floats.

NULL = unknown. 0 = known zero (§122A).

Aggregates (totals, budgets, dashboards) GROUP BY currency.
Never silently sum different currencies. Conversion happens
only with a stored rate and its rate date.

Native non-money units (TOKENS, CREDITS, XTR, ...) stay in
native amount / unit fields next to the money value. They
are not money.

Never label incomplete revenue minus cost as "profit". Use
"known contribution" with a completeness indicator.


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

A reservation belongs to the same owning run as its call
(§125).

STATUS: CURRENT (Phase 5) for paid AI calls (ai/calls.py,
ai/budget.py). The reservation is the ai_calls row: one
BEGIN IMMEDIATE transaction checks the caps (§127) against
what the day's and the month's calls already hold and
inserts the row as RESERVED with its estimated maximum
cost, before anything is sent. The estimate is an upper
bound from the catalog price: one input token per UTF-8
byte of the messages, plus a per-message overhead and the
serialized response schema, plus max_output_tokens. The
actual cost replaces it once known. A definite failure
without an answer releases it. A call that is RESERVED,
SUBMITTING or OUTCOME_UNKNOWN, ended with an unknown actual
cost, or got an answer that failed (INVALID_OUTPUT,
BAD_RESPONSE) keeps holding it. Each fallback ModelRef
reserves again before it is sent; a budget refusal never
falls back (DECISIONS P5-OUTCOME). A paid model without a
configured price is refused (PRICE_UNKNOWN) and never
called. A stopped worker's rows are settled as in §91A: an
unsent RESERVED row is released, a SUBMITTING row keeps
holding as OUTCOME_UNKNOWN.
Known gap: a GLOBAL call (no owning run) left RESERVED or
SUBMITTING by a crash keeps holding its estimate in its own
day and month.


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

STATUS: CURRENT (Phase 5) only for the optional global
daily / monthly limits: one factory-wide pair of USD caps
(paid AI policy below). Known gap: no per-call, per-job,
per-Content-Account, per-provider or per-experiment cap is
enforced. The [budgets] fields in configs/global.toml
(float USD, all 0) and their account overrides are not
enforced by any code; the Costs and account pages only
display them, marked as not enforced (§125A).

PAID AI POLICY (DECISIONS FA-BUDGET, 2026-10-02)

Committed / default configuration:

paid AI calls   DISABLED
daily cap       0
monthly cap     0

Tests and CI always use MockAIProvider (§156).

When the user explicitly enables real paid Phase 5 ranking,
the initial local beta caps are:

USD 2 per day
USD 20 per month

The caps are configurable. They are NEVER raised silently:
only a person changes them, through an audited command
(§123A). Learning, AI, Copilot and code defaults cannot
raise them (§108).

A paid call needs paid AI enabled AND a successful budget
reservation (§126) within every applicable cap.

STATUS: CURRENT (Phase 5, DECISIONS P5-PAID). The policy
is the factory-wide system_state row "ai.paid" (enabled
flag, daily and monthly caps in USD micros), default off
with caps 0 (ai/budget.py). The day and month windows are
fixed to Asia/Tashkent. A cap counts only USD calls; a
paid model priced in another currency is refused. The
only writer is the audited command set_paid_ai (audit
action ai.paid.set with its actor), called by
"factory ai paid on|off" and by the Providers page
(PUT /api/providers/paid-ai). It accepts only a person
(ui, cli or user:<name>), never a scheduler, policy,
Copilot or MCP client. The beta caps are applied only by a
person's action: "factory ai paid on" uses them when the
saved caps are 0 (other caps only with --daily-usd /
--monthly-usd), and the Providers page button applies
exactly them after a confirmation. "Off" keeps the caps.
The daily cap may not exceed the monthly cap. No AnyModel
catalog entry in configs/ai_routing.toml has a price yet,
so even with paid AI on every paid call is refused
(PRICE_UNKNOWN) until a person adds one; Discovery then
reports the AI ranking state NO_PRICE (also for a price in
another currency than the USD caps), and CAP_REACHED once
today's or this month's cap is used up.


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
# 128A. MONETIZATION
# =====================================================================

STATUS: FUTURE. Not in Phase 5.

Revenue categories (a classification, not four subsystems):

PLATFORM_REVENUE
AFFILIATE
SPONSORSHIP
OWN_PRODUCT

Future minimal domain:

Offer
Placement
TrackedLink
MonetizationEvent
RevenueSource

plus the Money value (§125A) and a CommercialDisclosure
state (§129A).

Do NOT create now: Advertiser, Partner, AffiliateProgram,
commercial Campaign, Contract, AdCreative, ConversionEvent,
FinanceLedger. ("Campaign" stays the topic campaign, §21.)

Platform revenue needs no artificial Offer.

Clicks are analytics, not money records. Platform revenue
estimates are analytics snapshots (§106). Commercial facts
(payouts, conversions, commissions, refunds) are
append-only MonetizationEvent history.

ATTRIBUTION

Publication is the attribution hub. A money record stores
only the attribution the external source actually reported
or that was recovered:

account
PlatformConnection
publication
offer
tracked link / code
attribution basis

PipelineRun, producer, CharacterVersion, ContentPattern,
creative mode, provider / model and experiment are
analytics joins through publication / provenance. Never copy
them onto every money row.

Viral Remake gets no separate finance subsystem.

COMMERCIAL LINKS

LLMs never invent or directly output final commercial URLs
or promo codes. They reference trusted IDs / placeholders. A
deterministic Factory link builder builds the final URLs
from trusted Offer / TrackedLink records.

Revenue that is not reported stays UNKNOWN, never 0
(§122A).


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
# 129A. POLICY AXES
# =====================================================================

Binding principles (DECISIONS FA-POLICY). Each axis is
enforced from the phase that first needs it: Budget in
Phase 5; Rights and Content Safety with the first
publishable content; AI Disclosure, Commercial Disclosure
and Consent / Likeness with generative and monetization
work (FUTURE).

ONE Factory-owned policy / checkpoint architecture with
INDEPENDENT axes:

Rights                  (§32)
Content Safety          (§129)
Budget                  (§126, §127)
Platform Policy         (§100A)
AI Disclosure
Commercial Disclosure
Consent / Likeness

No composite master score. One axis never compensates for
another. A blocking axis stops the item at the REVIEW gate
with an explicit reason (§132A); a new axis adds its own
reason code when it is built.

UNKNOWN rights block automatic publication (§32, AN-5).
Availability, searchability or transformation never imply
ownership or commercial reuse rights (§33).

AI DISCLOSURE

Whether published content must be labelled as AI-generated
or AI-altered is derived deterministically from its
provenance (§114) and the platform policy. It is never
chosen by an LLM or by Learning.

COMMERCIAL DISCLOSURE

Whether content must carry a commercial / paid-promotion
disclosure is derived deterministically from its active
commercial relationships (Offers, Placements, §128A). It is
never chosen by an LLM or by Learning, and it cannot be
bypassed.

CONSENT / LIKENESS

Content that uses the likeness or voice of a real,
identifiable person needs a valid ConsentRecord (§2D) that
covers that person and that use. Revoked or expired consent
blocks new use.

RIGHTS INHERITANCE FOR REPLACE

See §2B: a REPLACE output is never better than its Source's
rights; on a non-OWN / LICENSED / PARTNER Source it is
UNKNOWN.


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
Approval there never publishes UNKNOWN content: only a
resolved, evidenced rights state lifts the block
(DECISIONS PD-RIGHTSREVIEW).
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

PROMPTS AND CALL PROVENANCE (DECISIONS FA-PROMPT)

STATUS: CURRENT (Phase 5).

Prompts are version-controlled files in the repository.

Every AI call records:

- prompt id and hash
- provider id
- model id (the requested ModelRef, §45)
- served model / version when the provider reports it
- config snapshot reference
- usage
- cost (Money, §125A)
- latency
- result provenance (owning run, §125; role; outcome)

In Phase 5, prompts are configs/prompts/<id>.toml files with
an id, an integer version, a schema id and the system and
user text (factory/backend/ai/prompts.py). Untrusted data
fills marked slots only as JSON. ChatRunner
(factory/backend/ai/calls.py) writes one ai_calls row per
submission, before it is sent: provider and model, role,
the owning DiscoveryRun and account (or GLOBAL with a
reason), request_id and route_position (fallbacks share the
request_id), subject_key (the batch of Sources it judges),
state, served_model and provider_meta (response id, finish
reason), prompt_id, prompt_version, prompt_sha256 of the
exact text sent, schema_id, request_sha256, output_sha256,
input and output tokens, estimated and actual cost (Money),
latency_ms, error class and the created / submitted /
finished times. Prompt and answer text are not stored
(§29A). A call refused before its reservation (paid AI off,
no price, a cap would be exceeded) or skipped (no provider
instance, no key) writes no row.

Known gap: ai_calls has no config snapshot reference and no
settings columns. Temperature and max output tokens are
only inside request_sha256. The ranking config version
(configs/discovery_ranking.toml, "ranking-v2") is kept on
discovery_runs.ranking and source_scores.scorer_version;
the routing state has no version (§123A). Nothing checks
that a prompt's version changes when its text changes;
prompt_sha256 shows the text that was sent.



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

For local / open models, commercial safety covers the full
WorkflowRecipe dependency closure (§84B).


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

REMOTE COMPUTE (STATUS: FUTURE)

The local Factory stays the brain / orchestrator. A remote
GPU is an execution worker, not the main database or
application.

Execution targets may eventually be:

LOCAL_CPU
LOCAL_GPU
HOSTED_API
REMOTE_GPU

A manually provisioned remote ComfyUI / Wan worker is still
a MediaGenerationProvider endpoint (§84A). No
ComputeProvider is needed for it.

A ComputeProvider is introduced ONLY when the Factory itself
must:

- create / start a GPU machine
- select hardware
- attach storage
- manage its lifetime
- auto-stop it
- attribute compute-session costs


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
# 147A. AI COPILOT
# =====================================================================

STATUS: FUTURE. Not in Phase 5.

Copilot is an interactive, THIN consumer of Factory
services. It is NOT:

- a production engine
- an administrator
- a scheduler
- a background autonomous agent
- a second policy engine
- a second database path

Capabilities: READ and PROPOSE only.

No direct publish, spend, delete, credential, rights,
safety, disclosure or budget mutation. Every change goes
through a ChangeProposal (§147B).

Future minimum runtime: CopilotSession, CopilotLoop and the
ToolGateway (§147C). COPILOT is simply an AIRole for model
selection (§45A).

Rejected for now: LangGraph, CrewAI, AutoGen, multi-agent
hierarchies, A2A, background Copilot, reflection / planner
agent frameworks.

UI: a right-side contextual panel, not the primary
interface (§7).


# =====================================================================
# 147B. CHANGE PROPOSAL
# =====================================================================

STATUS: FUTURE.

ChangeProposal is the single path by which Copilot or an MCP
client can change anything. It is a first-class, generic
entity. Minimum shape:

scope (ACCOUNT / GLOBAL)
content_account_id
command
target type / id
payload
base_version
summary / rationale
evidence refs
proposed_by (typed actor, §123A)
status (e.g. PENDING, APPLIED, REJECTED, STALE, FAILED,
        EXPIRED)
decision fields
applied ref
failure reason
expires_at

No stored risk / permission fields: risk and required
confirmations come from the Factory command registry.

Optimistic concurrency is mandatory: base_version,
conditional update, STALE on mismatch, no automatic rebase.

Application path:

ChangeProposal
→ the user presses Apply
→ the SAME service command the normal UI uses (§123A)
→ all normal policy gates (§129A)


# =====================================================================
# 147C. TOOL GATEWAY AND MCP
# =====================================================================

STATUS: FUTURE. Not in Phase 5.

TOOL GATEWAY

One typed ToolGateway is reused by the in-process Copilot
and by the Factory-as-MCP-server. Internal tool kinds: READ
and PROPOSE. The only domain-write tool is
create_change_proposal. No direct tools such as
request_generation, request_publish or request_compute.

MCP BOUNDARY

MCP is interactive / research / extensibility
infrastructure. It is NEVER the unattended production path.

A typed adapter is mandatory when an integration:

- runs unattended
- changes public state
- spends money or quota
- creates authoritative production records
- acts through a PlatformConnection
- needs idempotency / reconciliation
- has legal or policy weight

MCP fits when a human is actively in the loop, the result
is research / reference material, failure is harmless and
no production reconciliation is needed.

MCP CLIENT

The Factory itself runs the MCP client. Never rely on
vendor-hosted MCP execution by a model provider for Factory
orchestration. The Factory discovers external tools and
exposes approved ones to the model through the normal
ChatModelProvider tool-calling contract (§45B).

Initial MCP use is Tools only. No MCP prompts, sampling,
roots, apps or tasks without a real need.

External tool permissions, per tool: OFF / ASK / AUTO
(default OFF). Once a Copilot session has loaded
Factory-private data, every external MCP call becomes ASK
and shows the complete outgoing arguments. Side-effecting
external tools are never AUTO.

MCP ON WINDOWS

A Windows Job Object is not a security sandbox. A stdio MCP
server is trusted, installed software. Local stdio servers
are added / configured only through the CLI, with the exact
executable and arguments shown and pinned. The web UI may
enable or disable a known server but never offers a "launch
arbitrary command" path.

FACTORY AS MCP SERVER

Local stdio first. Remote HTTP only after a real, secure
server deployment exists (§145). It reuses the same
ToolGateway and exposes READ tools and
create_change_proposal only: never direct publish, spend,
delete or security-policy changes. Even localhost MCP
clients get their own scoped client tokens; a CSRF header is
not local-process authentication.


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

MockAIProvider is REQUIRED (DECISIONS AN-7, FA-PROMPT):

- it exists before any paid AI call is possible;
- it is the default provider in tests and CI;
- it was built in Phase 5, step 1 (STATUS: CURRENT).

MockAIProvider (factory/backend/ai/mock.py) is
deterministic and offline, needs no key and costs nothing
(paid = false, priced at 0 USD in configs/ai_routing.toml).
It answers the Factory's own schemas through responders
keyed by schema id (discovery.rank_metadata.v1). For
failure tests, a script makes its next calls fail on
purpose (definite, rate limited, unknown outcome, invalid
JSON, wrong shape).

The ProviderRegistry builds the [providers.mock] instance
only when the setting ai_mock_enabled is true (environment
FACTORY_AI_MOCK_ENABLED; default false, because its answers
are canned, not judgements).

YouTube fixture mode (STATUS: CURRENT (Phase 5)): when the
setting youtube_fixture_file is set (environment
FACTORY_YOUTUBE_FIXTURE_FILE), the YouTube provider reads
that local JSON dataset instead of the API: no key, no
network. Quota is still booked in the ledger (credential
FIXTURE) and runs record data_origin FIXTURE. CI runs the
end-to-end tests with tests/fixtures/youtube_discovery.json
and the mock switched on.

Known gap: no role routes to the mock by default. Every
role in configs/ai_routing.toml names anymodel. Tests and CI
switch the mock on and route BULK_FILTER to mock /
mock-chat explicitly (set_role_model or
PUT /api/providers/roles/BULK_FILTER), or build a
ProviderRegistry from MockAIProvider instances. A role on
anymodel without a key is skipped before any reservation,
and paid AI is off by default.

No MockPublisher or MockDownloader exists yet. The Phase 2
[ai] "mock" keys in configs/global.toml predate the role
router and are not used by it.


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

Phase 5 Discovery UI (STATUS: CURRENT, Phase 5): account-
scoped (/a/<account key>/discovery, §7). It builds on the
Phase 4 Discovery page (discovery settings, topic overrides,
manual-search requests) and adds:

- DiscoveryProfiles: create, edit, delete
- run now / scheduled run
- results list with signals, why found, rights status and
  data provenance
- no virality probability (§14A)
- YouTube data shown per the approved route (§29A)

As built (DECISIONS P5-UI, P5-PROFILE):

- Tabs Results (default), Profiles and Account defaults.
  The URL keeps the tab (?view=profiles, ?view=settings)
  and the run shown (?run=<run id>). The global account
  selector is the only account control.
- A status strip shows the YouTube key state, today's
  searches and units against the Factory allowance, and
  whether AI ranking can run.
- States, in Factory wording (never provider text or a
  stack trace): no API key, quota used up, API failure
  (run FAILED with a Factory code), no profile yet, no
  run yet, no results, run in progress (queued, running,
  waiting to retry, no network worker), source
  unavailable or purged (§29A retention).
- Each signal is a level (HIGH / MEDIUM / LOW) or "not
  enough data" / "not computed", with reasons; never a
  number. Public counts (views, likes, comments,
  subscribers) are shown as reported, with the time
  observed.
- Thumbnails are the official https://i.ytimg.com URLs
  from the API, loaded by the browser and never copied or
  cached by the Factory. The CSP img-src allows that one
  external host (api/app.py).
- "Delete" archives the profile, so its runs and events
  stay readable; a profile can also be paused. A
  scheduled run is DAILY at a set time in the account's
  time zone. The supervisor's maintenance tick starts it,
  so it runs only while the supervisor runs
  (discovery/maintenance.py).

Known gap: the Phase 4 mode, topic and manual-search forms
now sit in Account defaults as saved settings. They start
no run and generate no queries; a run searches with its
profile's own queries (no SearchQueryGenerator yet). New
profiles start from the account's niche, keywords,
language, freshness, negative keywords, minimum views and
excluded channels; the account's source types, candidate
limit and daily target are not used by runs
(discovery/profiles.py).

Autopilot, Dry Run and Shorts creation arrive with the
phases that back them (§165).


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
PLATFORM PACKAGE (§100A)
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
4.1: RU/EN localization, AI gateway and role-routing
foundation (DECISIONS P41-*).

PHASE 4.2
Pre-Phase 5 closeout (DECISIONS FA-P42). CLOSED: merged
with PR #5 on 2026-10-06 (DECISIONS P42-CLOSE). Only these
four areas:
- AI routing changes through an audited command (§123A,
  P42-AUDIT)
- ai_calls cost columns → Money (§125A), existing data kept
  (P42-MONEY)
- UX scope corrections (§7, P42-NAV)
- Intentional worker stop (§148, §149, P42-STOP): a worker
  the factory stops on purpose (STOP ALL that cancels
  active workers, or safe shutdown) is never classified as
  crashed, never counts toward its slot's crash/failure
  count, never loses the current job attempt and never
  gets a crash restart backoff, including when Windows
  still reports the PID as alive for a moment after the
  exit (the is_alive / process-reap race)
Phase 5 starts only from verified main after the Phase 4.2
closeout, on the user's go.

PHASE 5
Discovery Foundation: YouTube only, intent CLIP_SOURCE only
(DECISIONS FA-P5SCOPE). CLOSED: steps 1-9 were
implemented on branch
claude/phase-5-discovery-foundation-s67ke8 (from main
2770530, DECISIONS P5-*), verified (step 10), reviewed by
the user and merged with PR #7 on 2026-10-12 (DECISIONS
P5-CLOSE). Phase 6 is not started. In this order:

1. AI foundation: ChatModelProvider contract (§45B),
   ProviderRegistry, RoleRouter, opaque ModelRef (§45),
   MockAIProvider (default in tests and CI, §156), AnyModel
   as one provider instance, prompt versioning and call
   provenance (§140), budget reservation for paid calls
   (§126), SDK retries off for paid calls (§91A).
2. Discovery data: DiscoveryProfile, DiscoveryRun,
   DiscoveryEvent, Source (factory-wide), SourceMetricSnapshot,
   SourceScore (§18A, §14A); migrations with `version` on
   mutable rows (§122A).
3. SourceProvider interface + YouTube Data API
   implementation (search + metadata only; API key in
   Windows Credential Manager).
4. YouTube quota ledger: daily search-call budget (default
   100 search calls), per-profile allocation, hard stop at
   the limit (§29A).
5. Retention job: refresh or delete third-party YouTube data
   and snapshots at retain_until (§29A).
6. Source-level dedup only: (provider, external_id) plus
   canonical URL normalisation (§26). The other five §88
   levels stay PLANNED.
7. Rights metadata: the provider-reported licence and
   provenance stored as evidence; default rights status
   UNKNOWN; nothing in Phase 5 sets OWN / LICENSED (§32).
8. Scores: CHANNEL_OUTLIER and VELOCITY (deterministic),
   NICHE_RELEVANCE and SHORT_POTENTIAL (AI ranking, metadata
   only), with reasons and provenance (§14A).
9. Discovery UI (account-scoped): profiles CRUD, run now /
   scheduled run, results list with signals, why found,
   rights status, data provenance; no virality probability
   (§161).
10. Verification run + short report, then STOP.

Phase 5 as built, where it deviates or chooses (DECISIONS
P5-*):
- Step 1: MockAIProvider is registered only when
  FACTORY_AI_MOCK_ENABLED=true (tests, CI, the e2e run)
  and is never a committed default route (P5-MOCK).
- Step 3: the key may also come from the YOUTUBE_API_KEY
  environment variable. Tests and CI read a committed JSON
  fixture (FACTORY_YOUTUBE_FIXTURE_FILE, P5-FIXTURE).
  Metadata reads are videos.list, channels.list and
  playlistItems.list (channel baseline).
- Step 4: a run checkpoints after every search call, so a
  retry repeats at most the one call that was out, and it
  never resends an AI batch that may have been billed
  (P5-RUNFAIL).
- Step 5: delete, never a quota-spending refresh; a later
  run that finds the video again refreshes it. The hourly
  purge runs from the supervisor, or by hand with factory
  discovery retention (P5-RETAIN).
- Step 8: VELOCITY compares a video only with the
  channel's uploads of a similar age (ranking-v2, P5-RANK).
- Step 9: "delete" archives a profile; scheduled runs are
  DAILY at a set time (P5-PROFILE). The Phase 4 mode,
  topic and manual-search settings start no runs (§161).

NOT in Phase 5: media download, ASR, clipping / render,
publishing, trend providers, ContentPattern, Viral Remake,
Characters, MediaGenerationProvider production integration,
ComfyUI, remote GPU, ComputeProvider, MCP, Copilot,
ChangeProposal, monetization, any second Source provider.

Paid AI stays disabled by default (§127). No AnyModel
model in configs/ai_routing.toml has a price yet, so a
paid call is refused (PRICE_UNKNOWN, §126) until a person
adds one; the AI signals then show as not computed.

WEDGE (DECISIONS 2026-10-13, PD-*)
The next work is the first product wedge, OWN/LICENSED
long-form → 3-5 clips → review → YouTube → metrics, built
as vertical slices, not as "Phase 6":
S1 File → Suggestions
S2 Review
S3 YouTube
S4 Results
S5 Watch Folder (optional, only after S1-S4 work)
Each slice starts only on the user's go and creates only
the persistence it needs (PD-PERSIST). Phases 6-12 below
no longer give the delivery order: their content is
re-sequenced into the slices. Where the spec says "Phase 6"
or "the first publisher phase", read the slice that needs
the item.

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
# 173A. WHAT NOT TO BUILD
# =====================================================================

Rejected for now (DECISIONS FA-DEFER). Revisit only when a
real, demonstrated need appears, and record the change in
DECISIONS first.

- full NLE / video editor
- own downloader
- own scene detector
- own diarization engine
- general node-graph engine
- separate Character engine
- separate Viral Remake backend
- WorkflowBackend core abstraction
- large ModelRegistry database
- separate finance ledger / accounting
- multi-agent framework
- autonomous Copilot
- MCP production backbone
- Factory-owned MCP bridge SDK
- ComputeProvider before lifecycle management is actually
  needed (§144)
- vector DB merely for Copilot
- any large registry / subsystem without a demonstrated
  consumer

Deferred entirely: not designed now. The trigger that
reopens each is in brackets.

- ComputeProvider [the Factory must start / stop billable
  machines, §144]
- separate SpeechProvider [streaming, phoneme, realtime TTS
  needs, §84A]
- dynamic cheapest / fastest routing [benchmark evidence,
  §45A]
- Postiz or another external Publisher backend
- remote HTTP MCP server [a secure server deployment exists,
  §147C]
- MCP prompts, sampling, roots, apps, tasks
- Wardrobe, Prop, Location, Relationship, EpisodeFormat,
  ContinuityReport, CharacterExperiment tables (§2D)
- Advertiser, Partner, AffiliateProgram, commercial
  Campaign, Contract, AdCreative, ConversionEvent,
  FinanceLedger (§128A)
- trend providers; intents TREND_RESEARCH /
  MOTION_REFERENCE / SCENE_REFERENCE in code (§18A)


# =====================================================================
# 174. FINAL ARCHITECTURAL RULE
# =====================================================================

The system must remain:

ONE MASTER CONTENT ENGINE

with:

TWO PRODUCER FAMILIES over ONE shared tail (§2A)
+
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