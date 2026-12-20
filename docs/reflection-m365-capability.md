# Reflection: the M365 capability

The milestone retro the owner reads. The capability runbook (`proposal-capability-runbook.md`
in kos-wiki-v2) is the standard this walk was measured against. The scope page
(`proposal-m365-capability-scope.md`) records the design decisions this reflection refers to.
Written 2026-12-20, after the live desktop verification.

STATUS: DRAFT - completed after the live verification lands.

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

## What went wrong, with evidence

TO BE COMPLETED FROM THE LIVE VERIFICATION.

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
