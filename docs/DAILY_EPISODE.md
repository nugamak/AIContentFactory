# Local automatic Daily episodes

The existing Daily profile can opt into automatic episode production. Choose a saved vertical Russian template with three five-second text-to-video shots, one fictional character and a locally provisioned Piper voice on that exact character revision. Configure local llama.cpp and the dedicated ComfyUI service before starting. The available profile uses the qualified local models and a 15-second output. Maintain the local weights, engine pins and permissions separately from the account profile.

In the account's Daily editor, set topics and a local time, enable assignments and automatic production, and save the rights basis. Choose whether to burn the saved dialogue as subtitles. For a partner graphic, upload a permitted PNG and set its time range. The profile saves the exact graphic digest and permission evidence. **Create episode** runs the selected account day immediately. The next scheduled tick creates the same kind of job. Replaying a request for the same account and day returns the original job.

The coordinator uses the existing CPU queue and persists stage identities. It pins the generated script and a new Creative Library storyboard before submitting three existing GPU scene jobs. Each scene job submits to ComfyUI at most once and reconciles ambiguous responses. After all three verified takes are available, the coordinator creates the speech lines, freezes the assembly choices and uses the existing assembly, source rights and Review render paths. A ready link refers to the exact Review item. Technical validation does not determine visual quality. The exact master still requires a human Review decision.

Disabling the Daily profile pauses new coordinator steps and future scheduled ticks. Existing child jobs can finish or be cancelled from Factory Queue. Resume the same saved profile to continue. Cancelling a coordinator stops its future steps. A ComfyUI process may finish work it already accepted. A resumed lookup of that task uses the stored ID.

If a generated line cannot fit its saved scene, the coordinator reports the speech engine failure and retains the scene results. Existing Daily take controls remain available for manual finishing. Review and publication rights remain account-scoped, and automatic production does not request publication.

## Local source quality

The saved automatic profile selects one existing Wan preset for all three shots. Legacy
profiles keep the 144 × 256 four-step preview. The optional 288 × 512 sixteen-step preset
uses more time and GPU memory. Neither setting changes the master resolution or guarantees
visual fidelity. Inspect the result in Review. Change the profile between episodes. A
policy change stops further steps under the previous policy and never regenerates an
already pinned shot. The one-off approved-input workflow does not invoke Wan.

## Connected shots from a topic

In Daily, choose a saved 9:16 RU template with three direct five-second text shots,
a fictional narrator and a configured local Piper voice. Enable assignments and
automatic production. In the Wan selector choose **Connected shots from a topic**.
Enter one or more topics, one per line. Set the account-local time and provide the
rights basis. Save the profile. There is no need to press **Create episode**.
Keep the PC and Factory running, with the local GPU cycle selected for that session.
Select the same executors on the next launch. Windows startup is separate.

The scheduler selects the topic for that day using its normal rotation. This mode
uses the template for format and voice. The writer sees the topic and local date
instead of the old story. A single pinned local Qwen call generates new Russian
directions and narration, one visual subject and setting, and three English motion
descriptions for Wan. The last three fields are data for fixed text nodes only.
An invalid script stops the automatic episode. It cannot fall back to template shots.
The saved new storyboard and script receipt remain linked to the account and entry.

The managed GPU worker generates shot 1 from text. In the original linked profile
(`wan-linked/1`), shots 2 and 3 use the middle
frame of shot 1 for appearance and the final frame of the preceding take for
continuity. Wan VACE receives the latter as a short starting condition. It
generates the rest of the movement. No user image, object detector, custom
trajectory, external video service or per-subject recipe is needed. The workflow
uses 25 frames per shot at 288 × 512 and 16 steps. It can drift or miss actions.
Use Review to inspect the exact result before making any publication decision.

For the revised profile choose **Connected shots · clear speech and steady subject**
(`wan-linked/2`) before saving a new schedule. The first two revisions use the same writer
protocol and require the same rights. Both are local and end at an undecided Review.

- In the revised profile the appearance sample is frame 21 (zero-based) of
  shot 1. This gives a subject more time to enter. The start of each subsequent
  shot remains conditioned on the preceding take's actual frame 24.
- The second shot receives two weakly conditioned closing samples to limit
  cumulative drift. The third shot keeps the starting condition but leaves
  the end open to motion. Its text repeats the first clause of the shared
  subject and the complete final cue and setting. Only the model creates the
  output frames. A missed detail in the first shot can persist. The middle
  shot may move less, and the final one can still distort a moving subject.
- For Denis, the revised profile selects `piper-denis-clear/1`. It projects
  pronunciation hints, short pauses and a 1.06 duration multiplier into the private
  UTF-8 CLI input. It keeps both noise settings at zero and the output volume at 0.60.
  The original dialogue, subtitle and script digest do not change. The episode
  stores the pronunciation input digest and WAV digest per scene. Other voices
  retain their previous synthesis behavior. A recording that runs over the scene
  must still fail validation. Listen for weak consonants and check stress in Review.
- Leave **Qwen seed for comparison** empty for normal rotation. For local A/B
  tests of independent profiles, set the original writer seed (0 through 2147483647).
  It persists with the schedule until cleared. Changing it cannot repeat a reserved
  day. The date, template, models and script affect reproducibility. Compare the
  actual script, storyboard digest, sampler seeds and first take before attributing
  differences to rendering.

**Connected shots · motion and diction** (`wan-linked/3`) keeps the same writer
contract, optional comparison seed, local weights and 15-second format. Select
it explicitly in the saved Daily profile. Existing assignments keep their version.

- Shots 1 and 2 use the graphs from revision 2. The last shot still starts
  from frame 24 of the preceding take. For local gestures Wan gets an earlier
  appearance sample from frame 18 of shot 1 and an open ending. For explicit
  ascent or descent of a named subject in the English cue, it gets frame 21 and
  a soft endpoint derived from the centre of the last verified frame. Only
  the conditioning input changes. A channel-range mask limits movement of
  neutral scenery. Muted subjects and colourful backgrounds can still confuse
  this heuristic.
  All 25 output frames pass through Wan,
  the VAE and the existing encoder. There is no user path to draw.
- This is a conservative wording heuristic. It assumes a centrally framed
  subject. It does not segment the subject, identify it across cuts, or verify
  the intended action. Watch for edge echoes, displaced background details
  and missing markings. A camera instruction, a negation or ambiguous travel
  verbs disable the directional hint. The native take still runs at 5 fps.
- The new Denis recipe `piper-denis-articulate/1` adds word stress and fixed
  phoneme hints for difficult Russian clusters. The voice input alone receives
  the hints. Existing stress marks and mixed identifiers bypass dictionary
  substitutions. Raw phoneme markup from the writer is rejected. An unfamiliar
  word may still sound wrong. Check pronunciation by listening to the downloaded
  master. Local recognition can miss or add letters on its own.

Camera inputs come only from the same episode's completed, authorized MP4s.
The coordinator reuses each frozen scene job and waits for its verified predecessor.
The worker validates the script, predecessor grants, account and packet, verifies
source bytes before decoding, and retains frame hashes across ambiguous submits.
Retiring a source grant also excludes derived takes. Changing the profile cannot
reassign an existing production day. Existing independent-shot profiles, approved
inputs and the one-off paper boat workflow retain their behavior.

## Smooth motion and speech check

Select **Connected shots · smooth motion and speech check** (`wan-linked/4`)
and save a new schedule version. It keeps revision 3's writer, seed option,
subjects, movement cues and local Wan graphs. Existing schedules retain their
selected profile. The computer and Factory must stay running with the local
cycle enabled for this session. Choose the local cycle again after restart.

1. Before submitting the first Wan shot, the coordinator records every line
   against the frozen plan. For Denis only, a complete line that exceeds the
   shot at length scale 1.06 gets one new reading at the model's normal 1.0.
   The text and phoneme cues stay fixed. A second overrun stops the episode
   before any video jobs. Shorten the line in a new version. The worker never
   truncates a line to fit.
2. Each completed WAV, recipe and digest is checkpointed under the episode
   lease. The coordinator verifies the saved lines before each scene request
   and again before assembly. Each line is then bound to its exact returned take.
3. The CPU edit recipe `wan-5-to-24/1` uses FFmpeg `tpad` and `minterpolate`
   on each 25-frame, 288 × 512 take separately, before captions, banners and
   the final resize. Each five-second segment has exactly 120 frames. The
   Review export follows its own timeline. Changing a take in a restored
   manual edit reverts to standard sampling. Layer-only edits keep the recipe
   when all selected take hashes match.
4. Check fast edges, overlapping objects and cuts in Review. Motion estimation
   can distort small details or leave a short hold. This profile does not
   add captured frames, repair missing markings or guarantee pronunciation.
   Choose revision 3 for the same conditioning without motion interpolation.

## An owned object across manual local takes

Use a fictional character with a single owned, still prop image per shot. In Creative Library
assign the PNG the Prop role, document its origin and bind that same reference in each
direct five-second shot of a vertical plan. Write one concrete description of the object in
the plan goal. Set the location and action in each shot. Use a single character and no
exclusions or real people. Save the version and assign it to Daily.

Start the desktop local generation cycle. Open the saved Daily assignment, expand the
assembly and select Generate a take for the shot. Verify the prop digest. Grant explicit
permission to use that image with local Wan, choose the take preset and confirm editing
rights. This action is per shot. Binding a reference for planning alone never starts a job.
Review the returned takes before assembly. Review of the exact master is still separate.

* Managed on-device Wan only. No arbitrary ComfyUI endpoint, external provider, product
  background upload or new queue. The original PNG is staged in the worker's private attempt
  directory only for local inference and is removed on normal exit or cancellation. Crash
  remnants follow normal local attempt cleanup. No input bytes are in the graph or logs.
* Conservative first format: RGB/RGBA still PNG, 8 bit, non-interlaced, at most 2048 pixels
  per side and 4 MiB. Export a plain PNG without embedded profiles or text chunks if needed.
  Other media, multiple references, real people or revoked rights are ineligible.
* Use the plan goal, location and action directly without facial traits, speech or pose
  boilerplate. The reference occupies a separate VACE latent which is trimmed before decode.
  This changes neither the plan version nor the original text-only workflow. Recovery uses
  the same prompt ID. Changing consent or preset cannot create a second take for that shot.
* This is appearance guidance, not an identity guarantee or a motion track. Scheduled
  text-only episodes still reject bound references. The three-shot paper boat experiment
  used additional custom animated guidance via an isolated local run. Its exact trajectories
  are not reproduced by this single-image feature.

## Local paper boat motion

Open a saved Daily assignment and expand **Edit a video from references**.
This opt-in path uses the assigned version directly. It does not update the script,
enable a timer, or grant publication or master approval. Keep the computer and
Factory.exe running. Select local GPU again when resuming after a restart.
Windows startup and clean-machine installation are separate acceptance tasks.

The first recipe, `paper-current/2`, is intentionally narrow.

- Use a Russian vertical plan with a fictional narrator and pinned Russian Piper voice.
  The episode pins the Denis voice with both noise scales set to zero and
  volume 0.60 for AAC headroom. This does not change older speech jobs.
  Bind the same owned object PNG to three direct five-second scenes. Give each a
  short spoken line, a stream setting and one unambiguous movement. Use one
  red folded paper boat with a bright triangular centre, on blue-green water,
  in the middle of a 9:16 PNG. A real face or an excluded reference is ineligible.
- Describe leaving the left bank, drifting right in close-up, then receding.
  The recipe interprets directional cues and shot scale across the three actions.
  The supplied plan and PNG remain immutable. No imported track is needed.
- Check the directions and the reference digest. Declare the origin and authorize
  local use once. The existing episode coordinator creates three managed local
  Wan tasks at 288 × 512. The GPU worker measures the illustration, projects
  paper facets and reflections, and produces 25 control frames per shot.
  VACE receives both the single still and the generated controls. Only Wan
  output can become a take. The worker records the control digest and removes
  temporary inputs. Unsupported artwork fails before prompt submission.
- Automatic episodes shows assembly, master checks and the link to Review.
  The original manual edit and text-based scheduled modes remain available.
  A different mode needs a new assignment if the scene is already reserved.
  A retry of the original request refers to the same parent and children.
  An ambiguous provider outcome never authorizes another POST.

The guide is an object-specific model of motion. It does not infer general
object geometry, guarantee identity or support arbitrary multi-object tracking.
