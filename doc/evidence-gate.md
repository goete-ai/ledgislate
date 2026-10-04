# Evidence sequence gate

G04.1 accepts the integration of tasks 04.01–04.06 through one scenario,
`tests/test_evidence_gate.py`, on a real store: message, stream, file and
directory captures with exact identities; two concurrent captures of identical
bytes; an interrupted stream that leaves nothing; a preview binding verified
after the source file changed, held, and referenced by a published generation;
import and execution provenance admitted only where policy and candidate allow;
a reference refused where retained evidence is required; a withdrawal and a
lossy derivation reported distinctly; and reclamation that removes abandoned
bytes while keeping everything published.

The scenario found that reclamation discarded the capture record of published
content once its hold expired. Reclamation now keeps any capture record whose
content a published transaction references.
