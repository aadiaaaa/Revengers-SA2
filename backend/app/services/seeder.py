from __future__ import annotations

from typing import Any

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.orm import Session

from app.models import (
    AssignmentRegistry,
    AssignmentRegistryCommitment,
    AssignmentRegistryLeaf,
    Centre,
    CentreKeyEnvelope,
    CentreReleaseEvent,
    EncryptedPackage,
    Exam,
    GenerationJob,
    PackageAuditLog,
    Paper,
    PaperQuestion,
    Question,
    ReleaseCertificate,
    ReleaseRequest,
    ReleaseToken,
    Setter,
    TokenReplayRecord,
    Topic,
    Trustee,
    TrusteeApproval,
)
from app.services.validation import normalize_content_hash


TOPICS_CATALOG = [
    ("TOP-01", "Algorithms & Complexity", "Asymptotic bounds, graph algorithms, dynamic programming, and NP-completeness."),
    ("TOP-02", "Operating Systems & Concurrency", "Process scheduling, virtual memory, synchronization primitives, and deadlocks."),
    ("TOP-03", "Computer Networks & Protocols", "TCP/IP congestion control, routing algorithms, DNS, and transport security."),
    ("TOP-04", "Database Systems & Internals", "Relational algebra, B+ tree indexing, ACID isolation, and query optimization."),
    ("TOP-05", "Systems & Information Security", "Threat modeling, access control, side-channel defenses, and memory safety."),
    ("TOP-06", "Distributed Consensus", "Raft, Paxos, vector clocks, CAP trade-offs, and Byzantine fault tolerance."),
    ("TOP-07", "Compiler Construction", "Lexical analysis, LR parsing, SSA intermediate form, and register allocation."),
    ("TOP-08", "Software Verification & Testing", "Formal invariants, symbolic execution, property-based testing, and coverage."),
    ("TOP-09", "Computer Architecture", "Pipelining, branch prediction, cache coherence, and instruction-level parallelism."),
    ("TOP-10", "Discrete Mathematics & Logic", "Combinatorics, recurrence relations, graph theory, and propositional proofs."),
]

TOPIC_CONCEPTS = {
    "TOP-01": [
        "Dijkstra shortest-path priority queue invariant",
        "Tarjan strongly connected components DFS low-link rule",
        "Master theorem recurrence asymptotic tight bound",
        "Amortized potential method for dynamic array doubling",
        "Kruskal minimum spanning tree union-find path compression",
        "Floyd-Warshall negative-cycle detection condition",
        "0/1 knapsack dynamic programming state transition",
        "Polynomial-time reduction from 3-SAT to Clique",
        "Quickselect expected linear-time pivot partition",
        "Topological sort in-degree queue invariant",
    ],
    "TOP-02": [
        "Multi-level feedback queue starvation prevention",
        "Translation lookaside buffer shootdown across cores",
        "Banker algorithm safe-sequence resource allocation",
        "Compare-and-swap lock-free stack ABA hazard",
        "Copy-on-write fork page-table fault handler",
        "Belady anomaly in FIFO page replacement",
        "Condition variable spurious wakeup predicate loop",
        "Inverted page table hash collision resolution",
        "Priority inheritance protocol against priority inversion",
        "epoll edge-triggered non-blocking descriptor drain",
    ],
    "TOP-03": [
        "TCP AIMD congestion window fast recovery threshold",
        "BGP autonomous system path loop prevention",
        "ARP cache poisoning mitigation with dynamic inspection",
        "QUIC 0-RTT handshake replay risk boundary",
        "OSPF link-state Dijkstra area flooding",
        "CIDR longest-prefix match trie forwarding",
        "HTTP/2 head-of-line blocking at TCP layer",
        "DNSSEC chain of trust DS record delegation",
        "Sliding window selective repeat sequence space",
        "ICMP Path MTU Discovery fragmentation-needed signal",
    ],
    "TOP-04": [
        "B+ tree leaf-node split sibling pointer update",
        "Serializable snapshot isolation write-skew anomaly",
        "Two-phase locking strict deadlock wait-for graph",
        "Write-ahead logging ARIES redo-undo recovery",
        "Hash join grace partitioning skew mitigation",
        "MVCC tuple visibility transaction-ID snapshot",
        "BCNF decomposition dependency preservation check",
        "Cost-based join ordering dynamic programming",
        "Covering index index-only scan visibility map",
        "Bloom filter false-positive rate sizing for LSM-tree",
    ],
    "TOP-05": [
        "Constant-time comparison mitigating timing side channels",
        "Bell-LaPadula no-read-up confidentiality property",
        "ASLR entropy reduction under partial pointer leak",
        "Control-flow integrity shadow call stack validation",
        "CSRF synchronizer token vs SameSite cookie defense",
        "Stack canary placement relative to saved frame pointer",
        "Role-based vs capability-based least privilege delegation",
        "Content Security Policy nonce script execution guard",
        "TOCTOU race condition in temporary file creation",
        "Secure boot measured PCR chain attestation",
    ],
    "TOP-06": [
        "Raft leader completeness log matching invariant",
        "Lamport logical clock partial ordering monotonicity",
        "PBFT 3f+1 quorum intersection under Byzantine faults",
        "Two-phase commit coordinator crash blocking window",
        "Consistent hashing virtual node load balancing",
        "Chandy-Lamport distributed snapshot channel marker",
        "Vector clock concurrent event detection rule",
        "Fencing token monotonic epoch guarding stale leases",
        "Gossip protocol anti-entropy state convergence",
        "Linearizability vs sequential consistency anomaly",
    ],
    "TOP-07": [
        "LALR(1) lookahead state merging reduce-reduce conflict",
        "Static single assignment dominance frontier phi placement",
        "Chaitin-Briggs graph coloring register spilling",
        "LL(1) left-recursion elimination FIRST/FOLLOW sets",
        "Dead-code elimination via liveness dataflow analysis",
        "Loop-invariant code motion preheader hoisting",
        "Tail-call optimization stack frame reuse condition",
        "Escape analysis stack-allocation eligibility",
        "Copy propagation reaching definitions fixed point",
        "Instruction scheduling pipeline hazard avoidance",
    ],
    "TOP-08": [
        "Hoare triple weakest precondition assignment rule",
        "MC/DC modified condition decision coverage independence",
        "Symbolic execution path constraint solver explosion",
        "Mutation testing equivalent mutant detection limit",
        "Loop invariant initialization maintenance termination",
        "Property-based testing shrinking counterexample",
        "Sanitizer shadow memory addressability metadata",
        "Design-by-contract Liskov behavioral subtyping",
        "Bounded model checking k-step unrolling counterexample",
        "Static taint analysis source-to-sink sanitization",
    ],
    "TOP-09": [
        "MESI cache coherence modified-to-shared bus snooping",
        "Tomasulo reservation station register renaming",
        "TAGE branch predictor geometric history tables",
        "Store-to-load forwarding store buffer disambiguation",
        "False sharing cache-line ping-pong across cores",
        "Reorder buffer precise exception commit order",
        "Set-associative cache conflict miss index aliasing",
        "SIMD lane divergence predication mask overhead",
        "Spectre v1 speculative bounds-check bypass",
        "DRAM row-buffer hit open-page scheduling policy",
    ],
    "TOP-10": [
        "Pigeonhole principle generalized subset sum bound",
        "Inclusion-exclusion derangement closed-form count",
        "Bipartite graph Hall marriage condition",
        "Euler planar graph face-edge-vertex inequality",
        "Structural induction correctness over binary trees",
        "Chromatic polynomial greedy coloring upper bound",
        "Catalan number balanced parenthesis bijection",
        "Modular multiplicative inverse via extended Euclid",
        "Generating function linear recurrence closed form",
        "Resolution refutation completeness in propositional logic",
    ],
}

DEPARTMENTS = [
    "Computer Science",
    "Information Security",
    "Distributed Systems",
    "Applied Mathematics",
    "Software Engineering",
    "Computer Engineering",
    "Verification Lab",
    "Network Systems",
]

CITIES_REGIONS = [
    ("New Delhi", "North"),
    ("Chandigarh", "North"),
    ("Jaipur", "North"),
    ("Lucknow", "North"),
    ("Mumbai", "West"),
    ("Pune", "West"),
    ("Ahmedabad", "West"),
    ("Nagpur", "West"),
    ("Bengaluru", "South"),
    ("Chennai", "South"),
    ("Hyderabad", "South"),
    ("Kochi", "South"),
    ("Kolkata", "East"),
    ("Bhubaneswar", "East"),
    ("Patna", "East"),
    ("Guwahati", "North-East"),
    ("Bhopal", "Central"),
    ("Indore", "Central"),
    ("Raipur", "Central"),
    ("Visakhapatnam", "South"),
]

FIRST_NAMES = [
    "Aarav", "Ananya", "Vikram", "Priya", "Rohan", "Meera", "Siddharth", "Kavya",
    "Arjun", "Neha", "Karthik", "Divya", "Aditya", "Sneha", "Nikhil", "Pooja",
    "Rahul", "Shreya", "Varun", "Ishita",
]

LAST_NAMES = [
    "Sharma", "Iyer", "Patel", "Nair", "Kulkarni", "Reddy", "Verma", "Menon",
    "Gupta", "Deshmukh", "Bhat", "Joshi", "Rao", "Mukherjee", "Kapoor", "Sinha",
    "Chauhan", "Banerjee", "Pillai", "Agarwal",
]


def seed_benchmark_dataset(db: Session, reset: bool = False) -> dict[str, Any]:
    """
    Seed the standard Ghost Paper 2.0 benchmark dataset into PostgreSQL:
    - 10 active topics
    - 40 active setters (75 questions each)
    - 3,000 active questions (300 per topic; 900 easy / 1500 medium / 600 hard)
    - 500 active examination centres
    - 1 default exam configuration (90 questions, 9/topic, max 6/setter, 1 mark/q, 500 centres)
    """
    existing_q_count = db.scalar(select(func.count(Question.id))) or 0
    if existing_q_count > 0 and not reset:
        return {
            "seeded": False,
            "message": "Dataset already present; pass reset=true to re-seed.",
            "questions": existing_q_count,
        }

    if reset:
        db.execute(delete(CentreReleaseEvent))
        db.execute(delete(TokenReplayRecord))
        db.execute(delete(ReleaseToken))
        db.execute(delete(CentreKeyEnvelope))
        db.execute(delete(ReleaseCertificate))
        db.execute(delete(TrusteeApproval))
        db.execute(delete(ReleaseRequest))
        db.execute(delete(Trustee))
        db.execute(delete(AssignmentRegistryCommitment))
        db.execute(delete(AssignmentRegistryLeaf))
        db.execute(update(AssignmentRegistry).values(previous_registry_id=None))
        db.execute(delete(AssignmentRegistry))
        db.execute(delete(PackageAuditLog))
        db.execute(delete(EncryptedPackage))
        db.execute(delete(PaperQuestion))
        db.execute(delete(Paper))
        db.execute(delete(GenerationJob))
        db.execute(delete(Exam))
        db.execute(delete(Question))
        db.execute(delete(Setter))
        db.execute(delete(Topic))
        db.execute(delete(Centre))
        db.flush()

    # 1. Insert 10 Topics (skip if any pre-exist)
    existing_topics = {
        t.code: t.id for t in db.scalars(select(Topic)).all()
    }
    topic_rows = []
    ordered_topic_codes: list[str] = []
    for idx, (code, name, desc) in enumerate(TOPICS_CATALOG):
        ordered_topic_codes.append(code)
        if code not in existing_topics:
            topic_rows.append(
                {
                    "code": code,
                    "name": name,
                    "description": desc,
                    "display_order": idx + 1,
                    "is_active": True,
                }
            )
    if topic_rows:
        inserted_t = db.execute(insert(Topic).returning(Topic.code, Topic.id), topic_rows).all()
        for tc, tid in inserted_t:
            existing_topics[tc] = tid
    topic_ids = [existing_topics[tc] for tc in ordered_topic_codes]

    # 2. Insert 40 Setters (reuse SET-001..SET-040 if pre-seeded by dev RBAC bootstrap)
    existing_setters = {
        s.code: s.id for s in db.scalars(select(Setter)).all()
    }
    setter_rows = []
    ordered_setter_codes: list[str] = []
    for s_idx in range(40):
        fn = FIRST_NAMES[s_idx % len(FIRST_NAMES)]
        ln = LAST_NAMES[(s_idx // 2 + s_idx) % len(LAST_NAMES)]
        code = f"SET-{s_idx + 1:03d}"
        ordered_setter_codes.append(code)
        if code not in existing_setters:
            setter_rows.append(
                {
                    "code": code,
                    "name": f"Dr. {fn} {ln}",
                    "email": f"setter.{s_idx + 1:03d}@ghostpaper.exam",
                    "department": DEPARTMENTS[s_idx % len(DEPARTMENTS)],
                    "primary_topic_id": topic_ids[s_idx % len(topic_ids)],
                    "is_active": True,
                }
            )
    if setter_rows:
        inserted_s = db.execute(insert(Setter).returning(Setter.code, Setter.id), setter_rows).all()
        for sc, sid in inserted_s:
            existing_setters[sc] = sid
    setter_ids = [existing_setters[sc] for sc in ordered_setter_codes]

    # 3. Insert 3,000 Questions (75 per setter, 300 per topic, 90 easy / 150 medium / 60 hard per topic)
    topic_slot_counters = [0] * 10
    question_rows: list[dict[str, Any]] = []
    q_seq = 1

    # Balance across setters (s_idx in 0..39) and slots (k in 0..74)
    # Using topic_idx = (s_idx + k) % 10 yields exactly 75/setter and 300/topic!
    for s_idx in range(40):
        for k in range(75):
            t_idx = (s_idx + k) % 10
            t_slot = topic_slot_counters[t_idx]
            topic_slot_counters[t_idx] += 1

            if t_slot < 90:
                difficulty = "easy"
            elif t_slot < 240:
                difficulty = "medium"
            else:
                difficulty = "hard"

            t_code, t_name, _ = TOPICS_CATALOG[t_idx]
            concepts = TOPIC_CONCEPTS[t_code]
            concept = concepts[t_slot % len(concepts)]
            variant = (t_slot // len(concepts)) + 1

            stem = (
                f"[{t_code} · {difficulty.upper()} · Item {q_seq:04d}] "
                f"With respect to {t_name}, evaluate the correctness of {concept} "
                f"under specification variant V{variant:02d} (Author {s_idx + 1:02d})."
            )
            correct_opt = ("A", "B", "C", "D")[(q_seq + t_idx + s_idx) % 4]
            question_rows.append(
                {
                    "code": f"Q-{q_seq:04d}",
                    "topic_id": topic_ids[t_idx],
                    "setter_id": setter_ids[s_idx],
                    "stem": stem,
                    "option_a": f"Invariant holds strictly under bounded parameters (case {q_seq:04d}-A).",
                    "option_b": f"Convergence requires auxiliary verification step (case {q_seq:04d}-B).",
                    "option_c": f"Throughput degrades quadratically past threshold (case {q_seq:04d}-C).",
                    "option_d": f"Constraint violates monotonicity under concurrent load (case {q_seq:04d}-D).",
                    "correct_option": correct_opt,
                    "difficulty": difficulty,
                    "marks": 1,
                    "status": "active",
                    "usage_count": 0,
                    "content_hash": normalize_content_hash(stem),
                }
            )
            q_seq += 1

    db.execute(insert(Question), question_rows)

    # 4. Insert 500 Examination Centres (400 online + 100 offline; reuse pre-seeded codes)
    existing_centre_codes = set(db.scalars(select(Centre.code)).all())
    centre_rows = []
    for c_idx in range(500):
        c_code = f"CTR-{c_idx + 1:03d}"
        if c_code in existing_centre_codes:
            continue
        city, region = CITIES_REGIONS[c_idx % len(CITIES_REGIONS)]
        batch_num = (c_idx // len(CITIES_REGIONS)) + 1
        connectivity = "offline" if c_idx >= 400 else "online"
        centre_rows.append(
            {
                "code": c_code,
                "name": f"{city} Secure Examination Centre #{batch_num:02d}",
                "city": city,
                "region": region,
                "capacity": 240 + (c_idx % 7) * 40,
                "connectivity_mode": connectivity,
                "is_active": True,
            }
        )
    if centre_rows:
        db.execute(insert(Centre), centre_rows)

    # 5. Insert Default Examination Blueprint
    exam = db.scalar(select(Exam).where(Exam.code == "GP-2026-MAIN"))
    if exam is None:
        exam = Exam(
            code="GP-2026-MAIN",
            title="National Secure Examination Cycle 2026",
            description=(
                "Standardized 90-mark multi-centre examination: 9 questions across each of 10 topics, "
                "capped at 6 questions per setter, 1 mark per question, balanced difficulty (27E / 45M / 18H), "
                "deployed across 500 examination centres."
            ),
            total_questions=90,
            questions_per_topic=9,
            max_per_setter=6,
            marks_per_question=1,
            total_marks=90,
            target_centres=500,
            target_easy=27,
            target_medium=45,
            target_hard=18,
            difficulty_tolerance=0,
            status="configured",
        )
        db.add(exam)
    db.commit()

    return {
        "seeded": True,
        "topics": len(ordered_topic_codes),
        "setters": len(ordered_setter_codes),
        "questions": len(question_rows),
        "centres": 500,
        "exam_code": exam.code,
    }
