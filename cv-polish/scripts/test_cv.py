from __future__ import annotations

import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import cv


def _write_json(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _make_passing_gate(ws: Path) -> None:
    _write_json(
        ws / "config.json",
        {
            "paper": "A4",
            "cv_language": "en",
            "chat_language": "es",
            "readback_quote": "Sí, todo lo que leíste es correcto.",
        },
    )
    (ws / "original.md").write_text(
        "Elena Morales\n"
        "Tel: +34 612-34-56-78 | elena.morales@example.com | Madrid, Spain\n\n"
        "Senior Platform Engineer — Northwind Labs (2021 - 2025)\n"
        "Managed cloud billing of $1,200,000 and cut deploy latency by\n"
        "   30 % across services.\n\n"
        "Skills: Python, Kubernetes, Terraform\n"
        "B.S. Computer Science, Universidad Autónoma de Madrid\n",
        encoding="utf-8",
    )
    _write_json(
        ws / "facts.json",
        [
            {
                "id": "F-001",
                "text": "Full name is Elena Morales",
                "source": "cv",
                "status": "confirmed",
                "quote": "Elena Morales",
            },
            {
                "id": "F-002",
                "text": "Contact: +34 612 345 678, elena.morales@example.com, Madrid, Spain",
                "source": "cv",
                "status": "confirmed",
                "quote": "Tel: +34 612-34-56-78 | elena.morales@example.com | Madrid, Spain",
                "topics": ["contact"],
            },
            {
                "id": "F-003",
                "text": "Targeting Staff Platform Engineer roles in European English-speaking tech companies",
                "source": "user",
                "status": "confirmed",
                "quote": "Busco puestos de Staff Platform Engineer en empresas europeas en inglés",
                "topics": ["target_role", "target_market"],
            },
            {
                "id": "F-004",
                "text": "Worked as Senior Platform Engineer at Northwind Labs in Madrid, Spain from 2021 to 2025",
                "source": "cv",
                "status": "confirmed",
                "quote": "Senior Platform Engineer — Northwind Labs (2021 - 2025)",
                "topics": ["role_identity"],
                "role": "R-1",
            },
            {
                "id": "F-005",
                "text": "Managed $1,200,000 cloud budget and cut deploy latency by 30% for 12 engineers",
                "source": "user",
                "status": "confirmed",
                "quote": "gestioné 1.200.000 dólares y bajamos latencia un 30 % para 12 ingenieros",
                "topics": ["role_results"],
                "role": "R-1",
            },
            {
                "id": "F-006",
                "text": "Uses Python, Kubernetes and Terraform daily",
                "source": "cv",
                "status": "confirmed",
                "quote": "Skills: Python, Kubernetes, Terraform",
                "topics": ["current_tools"],
            },
            {
                "id": "F-007",
                "text": "Holds B.S. Computer Science from Universidad Autónoma de Madrid",
                "source": "cv",
                "status": "confirmed",
                "quote": "B.S. Computer Science, Universidad Autónoma de Madrid",
                "topics": ["education"],
            },
            {
                "id": "F-008",
                "text": "Short internship at Fictional Corp",
                "source": "user",
                "status": "rejected",
                "quote": "mejor no pongamos esa práctica, era un error del borrador",
                "role": "R-2",
            },
        ],
    )
    _write_json(
        ws / "gaps.json",
        [
            {
                "id": "G-001",
                "topic": "employment_gaps",
                "question": "Were there any employment gaps of 6 months or more?",
                "severity": "blocking",
                "status": "answered",
                "answer": "No hubo ningún hueco laboral.",
                "fact_ids": [],
            },
            {
                "id": "G-002",
                "topic": "contradictions",
                "question": "Please confirm your dates and titles match across the timeline.",
                "severity": "blocking",
                "status": "answered",
                "answer": "Confirmado, de 2021 a 2025 en Northwind Labs.",
                "fact_ids": ["F-004"],
            },
            {
                "id": "G-003",
                "topic": "certifications",
                "question": "Do you hold any cloud certifications?",
                "severity": "optional",
                "status": "open",
                "answer": "",
                "fact_ids": [],
            },
        ],
    )


def _make_passing_cv(ws: Path) -> dict[str, object]:
    data: dict[str, object] = {
        "name": {"text": "ELENA MORALES", "fact_ids": ["F-001"]},
        "contact": [
            {"text": "+34 (612) 345.678", "fact_ids": ["F-002"]},
            {"text": "elena.morales@example.com", "fact_ids": ["F-002"]},
            {"text": "Madrid, Spain", "fact_ids": ["F-002"]},
        ],
        "headline": {"text": "Senior Platform Engineer", "fact_ids": ["F-004"]},
        "summary": {
            "text": "Platform engineer managing $1.2M cloud infrastructure across 12 engineers.",
            "fact_ids": ["F-004", "F-005"],
        },
        "impact": [
            {"text": "Reduced deploy latency by 30 % on $1.2 million platform spend", "fact_ids": ["F-005"]}
        ],
        "experience": [
            {
                "role": "R-1",
                "title": {"text": "senior platform engineer", "fact_ids": ["F-004"]},
                "employer": {"text": "Northwind Labs", "fact_ids": ["F-004"]},
                "location": {"text": "Madrid, Spain", "fact_ids": ["F-002", "F-004"]},
                "dates": {"text": "2021 – 2025", "fact_ids": ["F-004"]},
                "bullets": [
                    {
                        "text": "Oversaw 1.200.000 USD cloud budget for 12 engineers and cut latency 30%.",
                        "fact_ids": ["F-005"],
                    }
                ],
            }
        ],
        "skills": [{"text": "Python, Kubernetes, Terraform", "fact_ids": ["F-006"]}],
        "education": [
            {"text": "B.S. Computer Science, Universidad Autónoma de Madrid", "fact_ids": ["F-007"]}
        ],
    }
    _write_json(ws / "cv.json", data)
    return data


class InitTests(unittest.TestCase):
    def test_init_creates_starter_files_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "nested" / "elena"
            rc = cv.main(["init", str(ws)])
            self.assertEqual(rc, 0)
            self.assertTrue((ws / "config.json").is_file())
            self.assertTrue((ws / "original.md").is_file())
            self.assertTrue((ws / "facts.json").is_file())
            self.assertTrue((ws / "gaps.json").is_file())
            self.assertFalse((ws / "cv.json").exists())
            self.assertFalse((ws / "changes.json").exists())

            cfg = json.loads((ws / "config.json").read_text(encoding="utf-8"))
            self.assertEqual(
                cfg,
                {"paper": "A4", "cv_language": "en", "chat_language": "es", "readback_quote": ""},
            )
            self.assertEqual((ws / "original.md").read_text(encoding="utf-8"), "")
            self.assertEqual(json.loads((ws / "facts.json").read_text(encoding="utf-8")), [])
            self.assertEqual(json.loads((ws / "gaps.json").read_text(encoding="utf-8")), [])

            # Starter workspace must fail the gate.
            problems = cv.check(ws)
            self.assertTrue(any("readback_quote" in p for p in problems))
            self.assertTrue(any("facts.json" in p for p in problems))
            self.assertTrue(any("gaps.json" in p for p in problems))

    def test_init_never_overwrites_existing_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "marcus"
            ws.mkdir()
            (ws / "original.md").write_text("Marcus Vance CV\n", encoding="utf-8")
            (ws / "facts.json").write_text('[{"id": "F-1"}]\n', encoding="utf-8")
            cv.init(ws)
            self.assertEqual((ws / "original.md").read_text(encoding="utf-8"), "Marcus Vance CV\n")
            self.assertEqual((ws / "facts.json").read_text(encoding="utf-8"), '[{"id": "F-1"}]\n')
            self.assertTrue((ws / "config.json").is_file())
            self.assertTrue((ws / "gaps.json").is_file())

    def test_init_on_file_path_reports_error_without_traceback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            blocker = Path(tmp) / "not_a_dir"
            blocker.write_text("x", encoding="utf-8")
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                rc = cv.main(["init", str(blocker)])
            self.assertEqual(rc, 1)
            self.assertNotIn("Traceback", err.getvalue())
            self.assertIn("not_a_dir", err.getvalue())


class PassingAndCliTests(unittest.TestCase):
    def test_gate_stage_passes_without_cv_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                problems = cv.check(ws)
            self.assertEqual(problems, [])
            self.assertEqual(err.getvalue(), "")

            proc = subprocess.run(
                [sys.executable, str(Path(cv.__file__).resolve()), "check", str(ws)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0)
            self.assertEqual(proc.stderr, "")

    def test_full_stage_passes_with_cv_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            _make_passing_cv(ws)
            self.assertEqual(cv.check(ws), [])

    def test_education_may_be_omitted_when_gap_declined(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))
            for f in facts:
                if f["id"] == "F-007":
                    f["topics"] = []
            _write_json(ws / "facts.json", facts)

            gaps = json.loads((ws / "gaps.json").read_text(encoding="utf-8"))
            gaps.append(
                {
                    "id": "G-010",
                    "topic": "education",
                    "question": "What education would you like to include?",
                    "severity": "blocking",
                    "status": "declined",
                    "answer": "Prefiero no incluir educación.",
                    "fact_ids": [],
                }
            )
            _write_json(ws / "gaps.json", gaps)

            cv_data = _make_passing_cv(ws)
            del cv_data["education"]
            _write_json(ws / "cv.json", cv_data)
            self.assertEqual(cv.check(ws), [])


class ConfigFailureTests(unittest.TestCase):
    def test_invalid_paper_languages_and_empty_readback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            _write_json(
                ws / "config.json",
                {
                    "paper": "B5",
                    "cv_language": "fr",
                    "chat_language": "pt",
                    "readback_quote": "   ",
                    "extra": True,
                },
            )
            problems = cv.check(ws)
            self.assertEqual(len(problems), 5)
            self.assertTrue(any("paper" in p for p in problems))
            self.assertTrue(any("cv_language" in p for p in problems))
            self.assertTrue(any("chat_language" in p for p in problems))
            self.assertTrue(any("readback_quote" in p for p in problems))
            self.assertTrue(any("extra" in p for p in problems))


class FactsFailureAndWarningTests(unittest.TestCase):
    def test_empty_facts_file_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            _write_json(ws / "facts.json", [])
            problems = cv.check(ws)
            self.assertTrue(any("facts.json" in p and "empty" in p for p in problems))

    def test_unconfirmed_fact_empty_quote_bad_source_and_missing_cv_quote(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))
            facts.extend(
                [
                    {
                        "id": "F-090",
                        "text": "Pending fact",
                        "source": "user",
                        "status": "unconfirmed",
                        "quote": "creo que sí",
                    },
                    {
                        "id": "F-091",
                        "text": "Empty quote fact",
                        "source": "user",
                        "status": "confirmed",
                        "quote": "  ",
                    },
                    {
                        "id": "F-092",
                        "text": "Quote not in original.md",
                        "source": "cv",
                        "status": "confirmed",
                        "quote": "This sentence never appeared in the original CV",
                    },
                    {
                        "id": "F-093",
                        "text": "Bad source fact",
                        "source": "linkedin",
                        "status": "confirmed",
                        "quote": "Elena Morales",
                    },
                ]
            )
            _write_json(ws / "facts.json", facts)
            problems = cv.check(ws)
            self.assertTrue(any("F-090" in p and "unconfirmed" in p for p in problems))
            self.assertTrue(any("F-091" in p and "quote" in p for p in problems))
            self.assertTrue(any("F-092" in p and "original.md" in p for p in problems))
            self.assertTrue(any("F-093" in p and "source" in p for p in problems))

    def test_cv_quote_ignores_linebreaks_and_extra_spaces(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))
            facts.append(
                {
                    "id": "F-050",
                    "text": "Cut deploy latency by 30%",
                    "source": "cv",
                    "status": "confirmed",
                    "quote": "cut deploy latency by 30 % across services.",
                }
            )
            _write_json(ws / "facts.json", facts)
            self.assertEqual(cv.check(ws), [])

    def test_fact_number_absent_from_quote_warns_without_failing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))
            facts.append(
                {
                    "id": "F-077",
                    "text": "Mentored 8 junior engineers",
                    "source": "user",
                    "status": "confirmed",
                    "quote": "mentorizaba a ocho ingenieros junior",
                }
            )
            _write_json(ws / "facts.json", facts)
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                rc = cv.main(["check", str(ws)])
            self.assertEqual(rc, 0)
            self.assertIn("F-077", err.getvalue())
            self.assertIn("8", err.getvalue())


class GapsFailureTests(unittest.TestCase):
    def test_empty_gaps_file_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            _write_json(ws / "gaps.json", [])
            problems = cv.check(ws)
            self.assertTrue(any("gaps.json" in p and "empty" in p for p in problems))

    def test_open_blocking_gap_optional_always_blocking_and_missing_answer(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            gaps = json.loads((ws / "gaps.json").read_text(encoding="utf-8"))
            gaps.extend(
                [
                    {
                        "id": "G-020",
                        "topic": "custom_metric",
                        "question": "What was the SLA?",
                        "severity": "blocking",
                        "status": "open",
                        "answer": "",
                        "fact_ids": [],
                    },
                    {
                        "id": "G-021",
                        "topic": "current_tools",
                        "question": "Any more tools?",
                        "severity": "optional",
                        "status": "answered",
                        "answer": "Docker",
                        "fact_ids": [],
                    },
                    {
                        "id": "G-022",
                        "topic": "education",
                        "question": "Confirm degree?",
                        "severity": "blocking",
                        "status": "declined",
                        "answer": "   ",
                        "fact_ids": [],
                    },
                ]
            )
            _write_json(ws / "gaps.json", gaps)
            problems = cv.check(ws)
            self.assertTrue(any("G-020" in p and "open" in p for p in problems))
            self.assertTrue(any("G-021" in p and "blocking" in p for p in problems))
            self.assertTrue(any("G-022" in p and "answer" in p for p in problems))

    def test_non_declinable_topics_cannot_be_declined(self) -> None:
        non_declinable = ("target_role", "target_market", "contact", "role_identity", "contradictions")
        for topic in non_declinable:
            with self.subTest(topic=topic), tempfile.TemporaryDirectory() as tmp:
                ws = Path(tmp)
                _make_passing_gate(ws)
                gaps = json.loads((ws / "gaps.json").read_text(encoding="utf-8"))
                entry: dict[str, object] = {
                    "id": "G-099",
                    "topic": topic,
                    "question": "Question?",
                    "severity": "blocking",
                    "status": "declined",
                    "answer": "No quiero responder.",
                    "fact_ids": [],
                }
                if topic in ("role_identity",):
                    entry["role"] = "R-1"
                gaps.append(entry)
                _write_json(ws / "gaps.json", gaps)
                problems = cv.check(ws)
                self.assertTrue(
                    any("G-099" in p and "cannot be declined" in p for p in problems),
                    f"expected decline rejection for {topic}, got {problems}",
                )

    def test_employment_gaps_and_contradictions_require_gap_not_just_fact(self) -> None:
        for topic in ("employment_gaps", "contradictions"):
            with self.subTest(topic=topic), tempfile.TemporaryDirectory() as tmp:
                ws = Path(tmp)
                _make_passing_gate(ws)
                facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))
                facts.append(
                    {
                        "id": "F-088",
                        "text": "Timeline has no gaps or contradictions",
                        "source": "user",
                        "status": "confirmed",
                        "quote": "todo continuo",
                        "topics": [topic],
                    }
                )
                _write_json(ws / "facts.json", facts)
                gaps = [
                    g
                    for g in json.loads((ws / "gaps.json").read_text(encoding="utf-8"))
                    if g["topic"] != topic
                ]
                _write_json(ws / "gaps.json", gaps)
                problems = cv.check(ws)
                self.assertTrue(
                    any(topic in p for p in problems),
                    f"expected {topic} gap requirement failure, got {problems}",
                )

    def test_uncovered_always_blocking_topics_and_per_role_coverage(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))
            for f in facts:
                f.pop("topics", None)
            facts.append(
                {
                    "id": "F-060",
                    "text": "Earlier role at Halcyon Systems",
                    "source": "user",
                    "status": "confirmed",
                    "quote": "trabajé en Halcyon Systems",
                    "role": "R-3",
                }
            )
            _write_json(ws / "facts.json", facts)
            problems = cv.check(ws)
            for topic in ("target_role", "target_market", "contact", "education", "current_tools"):
                self.assertTrue(any(topic in p for p in problems), f"missing error for {topic}")
            for role in ("R-1", "R-3"):
                self.assertTrue(any(role in p and "role_identity" in p for p in problems))
                self.assertTrue(any(role in p and "role_results" in p for p in problems))
            # R-2 has only rejected facts and must NOT require coverage.
            self.assertFalse(any("R-2" in p for p in problems))

    def test_per_role_gap_without_role_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            gaps = json.loads((ws / "gaps.json").read_text(encoding="utf-8"))
            gaps.append(
                {
                    "id": "G-055",
                    "topic": "role_results",
                    "question": "Results?",
                    "severity": "blocking",
                    "status": "declined",
                    "answer": "Sin métricas.",
                    "fact_ids": [],
                }
            )
            _write_json(ws / "gaps.json", gaps)
            problems = cv.check(ws)
            self.assertTrue(any("G-055" in p and "role" in p for p in problems))

    def test_role_only_in_cv_json_must_have_per_role_coverage(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            cv_data = _make_passing_cv(ws)
            cv_data["experience"].append(
                {
                    "role": "R-9",
                    "title": {"text": "Senior Platform Engineer", "fact_ids": ["F-004"]},
                    "employer": {"text": "Northwind Labs", "fact_ids": ["F-004"]},
                    "dates": {"text": "2021 – 2025", "fact_ids": ["F-004"]},
                    "bullets": [{"text": "Cut latency 30%.", "fact_ids": ["F-005"]}],
                }
            )
            _write_json(ws / "cv.json", cv_data)
            problems = cv.check(ws)
            self.assertTrue(any("R-9" in p and "role_identity" in p for p in problems))
            self.assertTrue(any("R-9" in p and "role_results" in p for p in problems))


class CvJsonFailureAndNumberTests(unittest.TestCase):
    def test_unknown_keys_photo_address_and_education_year_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            cv_data = _make_passing_cv(ws)
            cv_data["photo"] = "elena.jpg"
            cv_data["street_address"] = "742 Evergreen Terrace"
            cv_data["hobby"] = {"text": "Chess", "fact_ids": ["F-001"]}
            cv_data["contact"].append({"text": "Calle Mayor 14, 28013 Madrid", "fact_ids": ["F-002"]})
            cv_data["summary"] = {"text": "Engineer ![avatar](headshot.png)", "fact_ids": ["F-004"]}
            cv_data["education"] = [
                {"text": "B.S. Computer Science, Universidad Autónoma de Madrid, 2020", "fact_ids": ["F-007"]}
            ]
            _write_json(ws / "cv.json", cv_data)
            problems = cv.check(ws)
            self.assertTrue(any("photo" in p.lower() for p in problems))
            self.assertTrue(any("street_address" in p or "street address" in p.lower() for p in problems))
            self.assertTrue(any("hobby" in p for p in problems))
            self.assertTrue(any("contact[3]" in p and "street address" in p.lower() for p in problems))
            self.assertTrue(any("summary" in p and "image" in p.lower() for p in problems))
            self.assertTrue(any("education[0]" in p and "2020" in p for p in problems))

    def test_english_street_address_in_location_refused_but_st_louis_allowed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))
            facts.append(
                {
                    "id": "F-040",
                    "text": "Based in St. Louis, MO",
                    "source": "user",
                    "status": "confirmed",
                    "quote": "St. Louis, MO",
                }
            )
            _write_json(ws / "facts.json", facts)
            cv_data = _make_passing_cv(ws)
            cv_data["experience"][0]["location"] = {"text": "St. Louis, MO", "fact_ids": ["F-040"]}
            _write_json(ws / "cv.json", cv_data)
            self.assertEqual(cv.check(ws), [])

            cv_data["experience"][0]["location"] = {"text": "742 Evergreen Terrace, St. Louis", "fact_ids": ["F-040"]}
            _write_json(ws / "cv.json", cv_data)
            problems = cv.check(ws)
            self.assertTrue(any("location" in p and "street address" in p.lower() for p in problems))

    def test_education_cannot_be_omitted_unless_declined(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            cv_data = _make_passing_cv(ws)
            del cv_data["education"]
            _write_json(ws / "cv.json", cv_data)
            problems = cv.check(ws)
            self.assertTrue(any("education" in p for p in problems))

    def test_fact_citations_empty_unknown_and_not_confirmed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            cv_data = _make_passing_cv(ws)
            cv_data["headline"] = {"text": "Senior Platform Engineer", "fact_ids": []}
            cv_data["summary"] = {"text": "Platform engineer", "fact_ids": ["F-999"]}
            cv_data["skills"] = [{"text": "Python", "fact_ids": ["F-008"]}]
            _write_json(ws / "cv.json", cv_data)
            problems = cv.check(ws)
            self.assertTrue(any("headline" in p and "fact_ids" in p for p in problems))
            self.assertTrue(any("summary" in p and "F-999" in p for p in problems))
            self.assertTrue(any("skills[0]" in p and "F-008" in p for p in problems))

    def test_name_title_employer_must_appear_verbatim_case_aside(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            cv_data = _make_passing_cv(ws)
            cv_data["name"] = {"text": "Elena M. Morales", "fact_ids": ["F-001"]}
            cv_data["experience"][0]["title"] = {"text": "Lead Cloud Architect", "fact_ids": ["F-004"]}
            cv_data["experience"][0]["employer"] = {"text": "Northwind", "fact_ids": ["F-005"]}
            _write_json(ws / "cv.json", cv_data)
            problems = cv.check(ws)
            self.assertTrue(any("cv.json (name)" in p for p in problems))
            self.assertTrue(any("title" in p and "R-1" in p for p in problems))
            self.assertTrue(any("employer" in p and "R-1" in p for p in problems))

    def test_number_normalisation_and_mismatch_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))
            facts.append(
                {
                    "id": "F-020",
                    "text": "Processed 50,000 events/sec and $2.5 billion volume at 99.95% SLA",
                    "source": "user",
                    "status": "confirmed",
                    "quote": "50.000 eventos por segundo, 2,5 mil millones de volumen y 99,95 % SLA",
                    "role": "R-1",
                }
            )
            _write_json(ws / "facts.json", facts)

            cv_data = _make_passing_cv(ws)
            cv_data["experience"][0]["bullets"].append(
                {
                    "text": "Handled 50k events/sec and $2.5B volume with 99.95 % SLA.",
                    "fact_ids": ["F-020"],
                }
            )
            _write_json(ws / "cv.json", cv_data)
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(cv.check(ws), [])
            self.assertEqual(err.getvalue(), "")

            # Now introduce unverified numbers in both a bullet and contact phone.
            cv_data["experience"][0]["bullets"][0] = {
                "text": "Oversaw $1.5M cloud budget for 12 engineers.",
                "fact_ids": ["F-005"],
            }
            cv_data["contact"][0] = {"text": "+34 (612) 345.999", "fact_ids": ["F-002"]}
            _write_json(ws / "cv.json", cv_data)
            problems = cv.check(ws)
            self.assertTrue(any("$1.5M" in p and "R-1" in p for p in problems))
            self.assertTrue(any("contact[0]" in p and "612" in p for p in problems))


class MalformedJsonAndWrongTypeTests(unittest.TestCase):
    def test_missing_workspace_and_missing_files_report_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing_ws = Path(tmp) / "does_not_exist"
            problems = cv.check(missing_ws)
            self.assertEqual(len(problems), 1)
            self.assertIn("does_not_exist", problems[0])

            empty_ws = Path(tmp) / "empty_dir"
            empty_ws.mkdir()
            problems = cv.check(empty_ws)
            self.assertEqual(len(problems), 4)
            for expected in ("config.json", "original.md", "facts.json", "gaps.json"):
                self.assertTrue(any(expected in p for p in problems), f"missing report for {expected}")

    def test_duplicate_fact_and_gap_ids_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))
            facts.append(dict(facts[0]))
            _write_json(ws / "facts.json", facts)

            gaps = json.loads((ws / "gaps.json").read_text(encoding="utf-8"))
            gaps.append(dict(gaps[0]))
            _write_json(ws / "gaps.json", gaps)

            problems = cv.check(ws)
            self.assertTrue(any("F-001" in p and "duplicate" in p for p in problems))
            self.assertTrue(any("G-001" in p and "duplicate" in p for p in problems))

    def test_malformed_json_gives_message_never_traceback(self) -> None:
        for filename in ("config.json", "facts.json", "gaps.json", "cv.json"):
            with self.subTest(filename=filename), tempfile.TemporaryDirectory() as tmp:
                ws = Path(tmp)
                _make_passing_gate(ws)
                _make_passing_cv(ws)
                (ws / filename).write_text("{broken json\n", encoding="utf-8")
                proc = subprocess.run(
                    [sys.executable, str(Path(cv.__file__).resolve()), "check", str(ws)],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(proc.returncode, 1)
                self.assertNotIn("Traceback", proc.stderr)
                self.assertIn(filename, proc.stderr)

    def test_wrong_types_report_all_problems_without_traceback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _write_json(ws / "config.json", ["not", "an", "object"])
            (ws / "original.md").write_text("Elena Morales\n", encoding="utf-8")
            _write_json(ws / "facts.json", ["not_a_dict", {"id": 123, "text": None, "source": 9, "status": False, "quote": [], "topics": "bad"}])
            _write_json(ws / "gaps.json", ["not_a_dict", {"id": None, "topic": 5, "question": [], "severity": 1, "status": {}, "fact_ids": "F-1"}])
            _write_json(ws / "cv.json", {"name": "Elena", "contact": "bad", "headline": 1, "summary": [], "experience": ["bad"], "skills": {}, "education": [123]})

            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                rc = cv.main(["check", str(ws)])
            self.assertEqual(rc, 1)
            output = err.getvalue()
            self.assertNotIn("Traceback", output)
            lines = [line for line in output.splitlines() if line.strip()]
            self.assertGreaterEqual(len(lines), 10)


if __name__ == "__main__":
    unittest.main()
