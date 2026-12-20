# Reflection: the M365 capability

The milestone retro the owner reads. The capability runbook (`proposal-capability-runbook.md`
in kos-wiki-v2) is the standard this walk was measured against. The scope page
(`proposal-m365-capability-scope.md`) records the design decisions this reflection refers to.
Written 2026-12-20, after the live desktop verification.

## What went right against the runbook

- Spec first, vectors and reference moving with the contract. The pack-format amendment and
  the ui vocabulary landed as one Spec change (Spec#524) with vectors before any consumer
  started, and every consumer lane built against the reference instead of guessing.
- The pre-consumer amendment shape held: the version stayed `phreak.pack/v1`, the member set
  only grew, and the two standing consumers (the video pack, the Registry fixtures) were
  re-packaged or amended in the same wave instead of left to break.
- The provider surface decision (agent tools through the registered app) satisfied the
  cross-platform rule by construction. No platform adapter was needed for the wrap itself;
  the one real platform mechanism (the Windows network grant) was named honestly
  (`internet-client`) and recorded as a debt on the POSIX side.
- The fixture-first benchmark: the pack bytes are identical between live and fixture; the
  fixture is the environment (a stub provider module), not a code path. The m365-mail task
  passed 5/5 through the real runner before the live drive ran.
- The Registry release followed the custody chain without a ratification round: the gen-2
  signers, the reviewed preimages, the immutability observed on the published release, and
  the gen-5 head reconstructed by the sanctioned catch-up walk from the gen-1 anchor.
- The disjoint lanes dispatched as subagents in parallel by default, exactly as R8 says: six
  lanes ran concurrently, serialized only on the Spec branch, and the whole walk fit in one
  session.

## What went wrong, with evidence

The live verification caught four failures the green suites did not. Each one is exactly the
gap the live-verification rule exists to close: the suites checked the parts, and nothing
checked the view until the real flow ran.

1. **The Store python cannot spawn inside the jail.** The first m365 venv was built over the
   Microsoft Store python, whose app-execution-alias stub is a reparse point the jailed child
   cannot follow. The interpreter probe failed with `The file cannot be accessed by the
   system`, and every tool run refused `exec.backend_unavailable`. Rebuilding the venv over
   the uv python fixed it. Evidence: the probe failure string in the session log; the same
   probe returning a Record after the rebuild.
2. **The SECURITY_CAPABILITIES struct layout was wrong.** `Capabilities` and
   `CapabilityCount` were swapped against `winnt.h`, invisible since the first lane because
   every container carried zero capabilities. The first real capability array refused with
   error 87. The Services lane fixed the layout and the `SE_GROUP_ENABLED` attribute (a
   capability SID without it lands disabled in the token and DNS still refuses, proven by
   experiment). Evidence: the Services lane report, commit bcfc58b.
3. **The jail's environment scrub had no account name.** `getpass.getuser()` falls through to
   the POSIX `pwd` module when none of its environment names are set, and the module does not
   exist on Windows. The provider's import chain calls `getuser()` at module import through
   exchangelib, so every jailed run crashed before reaching the tool. The executor now
   derives `USERNAME` from the profile directory the run already carries. Evidence: the node
   stderr traceback; Services commit 45079e5.
4. **The first jailed launch of a fresh tree takes minutes.** The on-access scan of the read
   tree blocks the shell long enough that a 300-second wait times out and the DevTools
   connection to the page stalls with the shell's blocked loop. The drive's final waits poll
   the node journal through the door instead, which stays readable. The cost is one-time per
   tree; the next turn settled in 11 seconds. Evidence: the drive timings in the session log.

Two tooling defects cost real time and are recorded so the next capability skips them: the
drive's wait compared a duration against an absolute epoch (`time.time() < 900`), exiting
after two polls, and the door's served log is a sliding window, so a whole-window count never
grows. The waits now poll the window's tail.

One presentation gap was found and closed during the walk: the projection and the app
rendered the message list correctly, but the verify harness first looked at a canvas that a
settings panel covered, then at a stale turn. The evidence discipline held: the decisive
checks ran against the journal and the real render, never against an assumption.

## What the live verification proved

The real product flow on this box. The screenshots live beside this file:
`assets/m365-live-capabilities-settings.png` (the settings view), `assets/m365-live-consent-modal.png`
(the ask-mode modal), and `assets/m365-live-message-list.png` (the rendered mailbox):

- The Capabilities settings view lists the installed m365 pack: 27 tools, each with its
  declared summary and the three-mode selector.
- `m365_whoami` in allow mode ran with no consent window: the engine floor forced consent,
  the standing answer approved `by=owner-standing`, the jailed run carried the
  `internet-client` grant, recorded in the journal beside the result, and the real Graph
  profile came back.
- The mail read rendered the message_list canvas block in the real app: the actual mailbox
  items with sender, subject, preview and timestamp, the test mail itself at the top.
- `m365_send_mail` in ask mode parked the turn and opened the in-window consent modal with
  the plain-language sentence from the pack's consent copy. The owner act approved it
  (`decision=approved by=owner-local`), the jailed run sent the mail through Graph
  (`sent: true`), and the message arrived in the owner's mailbox.
- The deny flip in the settings view took effect live, without a node restart: the user's
  override stored `deny`, the next whoami refused with no window and no run.

## What the next capability should change

- The descriptor shape between the host surface and the executor should be stated in one
  place. The manifest carries `{"need": "internet-client"}`; the executor consumes a flat
  string. The mapping lives in the host surface and was reconciled by hand across two
  lanes. One named rule in the pack contract would remove the seam.
- Tool descriptions carry the argument shapes because the pack format has no input_schema
  member. The model reads a generic object schema for every pack tool. A pack-format
  input_schema member (provider-maintained, digest-pinned like the rest) is the honest fix
  when the second pack needs it.
- The token cache custody stays a host-config credential grant. The DPAPI wrap question is
  open on the scope page for the owner.
- The interpreter provenance belongs in the deployment record. The Store-python failure was
  invisible until the jail; a deploy-time probe note (which base interpreter a venv carries)
  would have saved the first diagnosis round.
- The stub-script success rules should be part of every app-test boot script from the start:
  the first live drive answered every tool result with the failure fallback because the boot
  script carried no tool-success rule, and the flow read as broken when it was the fixture
  model that was mute.
