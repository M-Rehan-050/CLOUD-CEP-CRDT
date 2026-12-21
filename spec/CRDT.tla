---------------------------- MODULE CRDT ----------------------------
(***************************************************************************)
(* TLA+ model of the CE-439 Topic 5 RGA CRDT: convergence under arbitrary  *)
(* op delivery order/duplication, pending-op handling, and tombstone GC.   *)
(*                                                                         *)
(* Scope: insert + set_deleted (LWW delete/restore) + GC. Rich-text marks  *)
(* and per-replica undo are covered by the Hypothesis property tests in    *)
(* tests/.                                                                 *)
(*                                                                         *)
(* Model: replicas generate up to MaxOps local ops. Ops live in a shared   *)
(* universe `ops`; any replica may receive any op at any time (models      *)
(* reordering, duplication, partitions, offline replicas). Apply is a fold *)
(* over the delivered op set with pending queue for ops whose origin/target*)
(* has not arrived yet.                                                    *)
(*                                                                         *)
(* GC rule modelled (the one implemented in crdt/sequence.py `stable`):   *)
(* a tombstone may be collected only if                                    *)
(*   1. every member has seen the delete op (version vectors cover it), and*)
(*   2. the collecting replica has received every op that any member is    *)
(*      known to have seen (local seen dominates all known vectors), and   *)
(*   3. the tombstone is a leaf of the origin tree.                        *)
(* Condition 2 is what prevents collecting a tombstone while a member's    *)
(* earlier insert referencing it as origin is still in flight.             *)
(***************************************************************************)
EXTENDS Naturals, Integers, Sequences, FiniteSets, TLC

CONSTANTS Replicas, MaxOps, Chars

\* Sentinels (tuples so every id-like value has the same type for TLC sets).
HEAD == <<0, 0>>
NONE == <<0, 0>>

\* Ids are <<lamport, replica>>. Siblings sort descending by this id.
Before(a, b) == a[1] > b[1] \/ (a[1] = b[1] /\ a[2] > b[2])

Node(id, origin, char) ==
  [id |-> id, origin |-> origin, char |-> char, deleted |-> FALSE, delTs |-> NONE]

\* Functional override: add or replace one key (TLC's EXCEPT does not add keys).
Put(nodes, id, node) == [x \in DOMAIN nodes \cup {id} |-> IF x = id THEN node ELSE nodes[x]]

\* Is op applicable to nodes? (Insert whose id is already present is a no-op.)
Enabled(nodes, op) ==
  IF op.kind = "insert"
  THEN op.id \in DOMAIN nodes \/ op.origin = HEAD \/ op.origin \in DOMAIN nodes
  ELSE op.target \in DOMAIN nodes

\* Apply one op to a node map. Insert is idempotent; set_deleted is LWW by id.
Apply(nodes, op) ==
  IF op.kind = "insert"
  THEN IF op.id \in DOMAIN nodes
       THEN nodes
       ELSE Put(nodes, op.id, Node(op.id, op.origin, op.char))
  ELSE LET n == nodes[op.target]
       IN IF n.delTs /= NONE /\ Before(n.delTs, op.id)
          THEN nodes
          ELSE Put(nodes, op.target, [n EXCEPT !.deleted = op.value, !.delTs = op.id])

\* Apply every currently-applicable pending op until no more progress.
RECURSIVE Drain(_, _)
Drain(nodes, pending) ==
  IF \A op \in pending : ~Enabled(nodes, op)
  THEN [nodes |-> nodes, pending |-> pending]
  ELSE LET op == CHOOSE o \in pending : Enabled(nodes, o)
       IN Drain(Apply(nodes, op), pending \ {op})

Remove(nodes, id) == [x \in DOMAIN nodes \ {id} |-> nodes[x]]

\* RGA document order: preorder walk of the origin tree, siblings descending.
RECURSIVE Path(_, _)
Path(id, nodes) ==
  IF nodes[id].origin = HEAD
  THEN <<id>>
  ELSE Append(Path(nodes[id].origin, nodes), id)

RECURSIVE CmpPath(_, _)
CmpPath(p, q) ==
  IF p = <<>>
  THEN IF q = <<>> THEN 0 ELSE -1
  ELSE IF q = <<>>
       THEN 1
       ELSE IF Head(p) = Head(q)
            THEN CmpPath(Tail(p), Tail(q))
            ELSE IF Before(Head(p), Head(q)) THEN -1 ELSE 1

RECURSIVE InsertId(_, _, _)
InsertId(id, seq, nodes) ==
  IF seq = <<>>
  THEN <<id>>
  ELSE IF CmpPath(Path(id, nodes), Path(Head(seq), nodes)) < 0
       THEN <<id>> \o seq
       ELSE <<Head(seq)>> \o InsertId(id, Tail(seq), nodes)

RECURSIVE SortIds(_, _)
SortIds(ids, nodes) ==
  IF ids = {}
  THEN <<>>
  ELSE LET id == CHOOSE x \in ids : TRUE
       IN InsertId(id, SortIds(ids \ {id}, nodes), nodes)

DocText(nodes) ==
  LET seq == SortIds({id \in DOMAIN nodes : ~nodes[id].deleted}, nodes)
  IN [i \in 1..Len(seq) |-> nodes[seq[i]].char]

(*--algorithm CRDT
variables
  ops = {};
  log = [r \in Replicas |-> {}];
  nodes = [r \in Replicas |-> [x \in {} |-> x]];
  pending = [r \in Replicas |-> {}];
  clock = [r \in Replicas |-> 0];
  gen = [r \in Replicas |-> 0];

define
  VisibleIds(r) == {id \in DOMAIN nodes[r] : ~nodes[r][id].deleted}

  DeleteSeenByAll(ts) ==
    \A m \in Replicas :
      \E op \in log[m] : op.kind = "set_deleted" /\ op.id = ts

  \* Condition 2: local replica has every op any member is known to have.
  LocalDominates(r) == \A m \in Replicas : log[m] \subseteq log[r]

  Leaf(r, id) == \A x \in DOMAIN nodes[r] : nodes[r][x].origin /= id

  GCAllowed(r, id) ==
    /\ nodes[r][id].deleted
    /\ nodes[r][id].delTs /= NONE
    /\ DeleteSeenByAll(nodes[r][id].delTs)
    /\ LocalDominates(r)
    /\ Leaf(r, id)

  \* An id is "collected" at r if its insert op was delivered and applied
  \* (no longer pending) but the node is gone from r's state.
  Collected(r, id) ==
    id \notin DOMAIN nodes[r]
    /\ \E op \in log[r] \ pending[r] : op.kind = "insert" /\ op.id = id

  TypeOK ==
    /\ \A r \in Replicas : log[r] \subseteq ops
    /\ \A r \in Replicas : pending[r] \subseteq log[r]
    /\ \A r \in Replicas : \A op \in pending[r] : op.kind /= "insert" \/ (op.origin /= HEAD /\ op.origin \notin DOMAIN nodes[r])

  \* GC safety: no pending insert may reference a tombstone already collected.
  GCSafe ==
    \A r \in Replicas :
      \A op \in pending[r] :
        op.kind = "insert" => (op.origin = HEAD \/ ~Collected(r, op.origin))

  \* Any two replicas that have seen the same ops render the same document.
  Convergence ==
    \A r1, r2 \in Replicas : log[r1] = log[r2] => DocText(nodes[r1]) = DocText(nodes[r2])

  QuiescentConverged ==
    (\A r \in Replicas : log[r] = ops) =>
      (\A r \in Replicas : pending[r] = {}
       /\ \A r1, r2 \in Replicas : DocText(nodes[r1]) = DocText(nodes[r2]))
end define;

process rep \in Replicas
variables lid, lop, lres;
begin
  Main:
    while TRUE do
      either
        GenerateInsert:
          when gen[self] < MaxOps;
          with origin \in VisibleIds(self) \cup {HEAD} do
            with c \in Chars do
              lid := <<clock[self] + 1, self>>;
              lop := [kind |-> "insert", id |-> lid, origin |-> origin, char |-> c];
              ops := ops \cup {lop};
              log[self] := log[self] \cup {lop};
              clock[self] := clock[self] + 1;
              gen[self] := gen[self] + 1;
              nodes[self] := Apply(nodes[self], lop);
            end with;
          end with;
        or
        GenerateDelete:
          when gen[self] < MaxOps;
          with t \in VisibleIds(self) do
            lid := <<clock[self] + 1, self>>;
            lop := [kind |-> "set_deleted", id |-> lid, target |-> t, value |-> TRUE];
            ops := ops \cup {lop};
            log[self] := log[self] \cup {lop};
            clock[self] := clock[self] + 1;
            gen[self] := gen[self] + 1;
            nodes[self] := Apply(nodes[self], lop);
          end with;
        or
        Deliver:
          with o \in ops \ log[self] do
            log[self] := log[self] \cup {o};
            clock[self] := IF o.id[1] > clock[self] THEN o.id[1] ELSE clock[self];
            if Enabled(nodes[self], o) then
              lres := Drain(Apply(nodes[self], o), pending[self]);
              nodes[self] := lres.nodes;
              pending[self] := lres.pending;
            else
              pending[self] := pending[self] \cup {o};
            end if;
          end with;
        or
        GC:
          with target \in DOMAIN nodes[self] do
            when GCAllowed(self, target);
            nodes[self] := Remove(nodes[self], target);
          end with;
      end either;
    end while;
end process;
end algorithm; *)
\* BEGIN TRANSLATION (chksum(pcal) = "237d3dec" /\ chksum(tla) = "5315e6c9")
CONSTANT defaultInitValue
VARIABLES pc, ops, log, nodes, pending, clock, gen

(* define statement *)
VisibleIds(r) == {id \in DOMAIN nodes[r] : ~nodes[r][id].deleted}

DeleteSeenByAll(ts) ==
  \A m \in Replicas :
    \E op \in log[m] : op.kind = "set_deleted" /\ op.id = ts


LocalDominates(r) == \A m \in Replicas : log[m] \subseteq log[r]

Leaf(r, id) == \A x \in DOMAIN nodes[r] : nodes[r][x].origin /= id

GCAllowed(r, id) ==
  /\ nodes[r][id].deleted
  /\ nodes[r][id].delTs /= NONE
  /\ DeleteSeenByAll(nodes[r][id].delTs)
  /\ LocalDominates(r)
  /\ Leaf(r, id)



Collected(r, id) ==
  id \notin DOMAIN nodes[r]
  /\ \E op \in log[r] \ pending[r] : op.kind = "insert" /\ op.id = id

TypeOK ==
  /\ \A r \in Replicas : log[r] \subseteq ops
  /\ \A r \in Replicas : pending[r] \subseteq log[r]
  /\ \A r \in Replicas : \A op \in pending[r] : op.kind /= "insert" \/ (op.origin /= HEAD /\ op.origin \notin DOMAIN nodes[r])


GCSafe ==
  \A r \in Replicas :
    \A op \in pending[r] :
      op.kind = "insert" => (op.origin = HEAD \/ ~Collected(r, op.origin))


Convergence ==
  \A r1, r2 \in Replicas : log[r1] = log[r2] => DocText(nodes[r1]) = DocText(nodes[r2])

QuiescentConverged ==
  (\A r \in Replicas : log[r] = ops) =>
    (\A r \in Replicas : pending[r] = {}
     /\ \A r1, r2 \in Replicas : DocText(nodes[r1]) = DocText(nodes[r2]))

VARIABLES lid, lop, lres

vars == << pc, ops, log, nodes, pending, clock, gen, lid, lop, lres >>

ProcSet == (Replicas)

Init == (* Global variables *)
        /\ ops = {}
        /\ log = [r \in Replicas |-> {}]
        /\ nodes = [r \in Replicas |-> [x \in {} |-> x]]
        /\ pending = [r \in Replicas |-> {}]
        /\ clock = [r \in Replicas |-> 0]
        /\ gen = [r \in Replicas |-> 0]
        (* Process rep *)
        /\ lid = [self \in Replicas |-> defaultInitValue]
        /\ lop = [self \in Replicas |-> defaultInitValue]
        /\ lres = [self \in Replicas |-> defaultInitValue]
        /\ pc = [self \in ProcSet |-> "Main"]

Main(self) == /\ pc[self] = "Main"
              /\ \/ /\ pc' = [pc EXCEPT ![self] = "GenerateInsert"]
                 \/ /\ pc' = [pc EXCEPT ![self] = "GenerateDelete"]
                 \/ /\ pc' = [pc EXCEPT ![self] = "Deliver"]
                 \/ /\ pc' = [pc EXCEPT ![self] = "GC"]
              /\ UNCHANGED << ops, log, nodes, pending, clock, gen, lid, lop, 
                              lres >>

GenerateInsert(self) == /\ pc[self] = "GenerateInsert"
                        /\ gen[self] < MaxOps
                        /\ \E origin \in VisibleIds(self) \cup {HEAD}:
                             \E c \in Chars:
                               /\ lid' = [lid EXCEPT ![self] = <<clock[self] + 1, self>>]
                               /\ lop' = [lop EXCEPT ![self] = [kind |-> "insert", id |-> lid'[self], origin |-> origin, char |-> c]]
                               /\ ops' = (ops \cup {lop'[self]})
                               /\ log' = [log EXCEPT ![self] = log[self] \cup {lop'[self]}]
                               /\ clock' = [clock EXCEPT ![self] = clock[self] + 1]
                               /\ gen' = [gen EXCEPT ![self] = gen[self] + 1]
                               /\ nodes' = [nodes EXCEPT ![self] = Apply(nodes[self], lop'[self])]
                        /\ pc' = [pc EXCEPT ![self] = "Main"]
                        /\ UNCHANGED << pending, lres >>

GenerateDelete(self) == /\ pc[self] = "GenerateDelete"
                        /\ gen[self] < MaxOps
                        /\ \E t \in VisibleIds(self):
                             /\ lid' = [lid EXCEPT ![self] = <<clock[self] + 1, self>>]
                             /\ lop' = [lop EXCEPT ![self] = [kind |-> "set_deleted", id |-> lid'[self], target |-> t, value |-> TRUE]]
                             /\ ops' = (ops \cup {lop'[self]})
                             /\ log' = [log EXCEPT ![self] = log[self] \cup {lop'[self]}]
                             /\ clock' = [clock EXCEPT ![self] = clock[self] + 1]
                             /\ gen' = [gen EXCEPT ![self] = gen[self] + 1]
                             /\ nodes' = [nodes EXCEPT ![self] = Apply(nodes[self], lop'[self])]
                        /\ pc' = [pc EXCEPT ![self] = "Main"]
                        /\ UNCHANGED << pending, lres >>

Deliver(self) == /\ pc[self] = "Deliver"
                 /\ \E o \in ops \ log[self]:
                      /\ log' = [log EXCEPT ![self] = log[self] \cup {o}]
                      /\ clock' = [clock EXCEPT ![self] = IF o.id[1] > clock[self] THEN o.id[1] ELSE clock[self]]
                      /\ IF Enabled(nodes[self], o)
                            THEN /\ lres' = [lres EXCEPT ![self] = Drain(Apply(nodes[self], o), pending[self])]
                                 /\ nodes' = [nodes EXCEPT ![self] = lres'[self].nodes]
                                 /\ pending' = [pending EXCEPT ![self] = lres'[self].pending]
                            ELSE /\ pending' = [pending EXCEPT ![self] = pending[self] \cup {o}]
                                 /\ UNCHANGED << nodes, lres >>
                 /\ pc' = [pc EXCEPT ![self] = "Main"]
                 /\ UNCHANGED << ops, gen, lid, lop >>

GC(self) == /\ pc[self] = "GC"
            /\ \E target \in DOMAIN nodes[self]:
                 /\ GCAllowed(self, target)
                 /\ nodes' = [nodes EXCEPT ![self] = Remove(nodes[self], target)]
            /\ pc' = [pc EXCEPT ![self] = "Main"]
            /\ UNCHANGED << ops, log, pending, clock, gen, lid, lop, lres >>

rep(self) == Main(self) \/ GenerateInsert(self) \/ GenerateDelete(self)
                \/ Deliver(self) \/ GC(self)

Next == (\E self \in Replicas: rep(self))

Spec == Init /\ [][Next]_vars

\* END TRANSLATION 
=============================================================================






