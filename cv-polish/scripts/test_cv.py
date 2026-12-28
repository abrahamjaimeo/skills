from __future__ import annotations

import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest import mock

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

    def test_per_role_topic_without_role_in_facts_fails(self) -> None:
        for topic in ("role_identity", "role_results"):
            with self.subTest(topic=topic), tempfile.TemporaryDirectory() as tmp:
                ws = Path(tmp)
                _make_passing_gate(ws)
                facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))
                facts.append(
                    {
                        "id": "F-095",
                        "text": "Led platform reliability work",
                        "source": "user",
                        "status": "confirmed",
                        "quote": "lideré fiabilidad de plataforma",
                        "topics": [topic],
                    }
                )
                _write_json(ws / "facts.json", facts)
                problems = cv.check(ws)
                self.assertTrue(
                    any("F-095" in p and topic in p and "role" in p for p in problems),
                    problems,
                )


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


class EmptyOriginalAndUnknownGapFactTests(unittest.TestCase):
    def test_empty_or_blank_original_md_fails_and_nonempty_passes(self) -> None:
        for content in ("", "   \n\t\n  "):
            with self.subTest(content=repr(content)), tempfile.TemporaryDirectory() as tmp:
                ws = Path(tmp)
                _make_passing_gate(ws)
                # Switch all facts to source='user' so quote matching doesn't mask the empty original.md error.
                facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))
                for f in facts:
                    f["source"] = "user"
                _write_json(ws / "facts.json", facts)
                (ws / "original.md").write_text(content, encoding="utf-8")
                problems = cv.check(ws)
                self.assertTrue(any("original.md" in p and "empty" in p for p in problems), problems)

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            self.assertEqual(cv.check(ws), [])

    def test_gap_citing_unknown_fact_fails_and_known_fact_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            gaps = json.loads((ws / "gaps.json").read_text(encoding="utf-8"))
            gaps[0]["fact_ids"] = ["F-999"]
            _write_json(ws / "gaps.json", gaps)
            problems = cv.check(ws)
            self.assertTrue(any("G-001" in p and "F-999" in p for p in problems), problems)

            gaps[0]["fact_ids"] = ["F-004"]
            _write_json(ws / "gaps.json", gaps)
            self.assertEqual(cv.check(ws), [])


class ApproximateNumberTests(unittest.TestCase):
    def test_invalid_approximate_type_in_facts_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))
            facts[4]["approximate"] = "yes"
            _write_json(ws / "facts.json", facts)
            problems = cv.check(ws)
            self.assertTrue(any("F-005" in p and "approximate" in p for p in problems), problems)

    def test_approximate_markers_pass_and_unmarked_or_distant_marker_fails(self) -> None:
        markers = [
            "Managed about $1.2M budget and cut latency by About a 30%.",
            "Managed around $1.2M budget and cut latency by around 30%.",
            "Managed approximately $1.2M budget and cut latency by APPROXIMATELY 30%.",
            "Managed approx. $1.2M budget and cut latency by approx. 30%.",
            "Managed ~$1.2M budget and cut latency by ~ 30%.",
            "Gestionó aprox. $1.2M y bajó latencia aproximadamente 30%.",
            "Gestionó cerca de $1.2M y bajó latencia cerca de un 30%.",
            "Gestionó alrededor de 1.200.000 y bajó latencia unos 30%.",
            "Gestionó unas 12 regiones y bajó latencia unas 30%.",
        ]
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))
            facts.append(
                {
                    "id": "F-030",
                    "text": "Managed ~$1.2M budget across 12 regions and cut latency by ~30%",
                    "source": "user",
                    "status": "confirmed",
                    "quote": "aproximadamente 1.2M en 12 regiones y 30%",
                    "approximate": True,
                    "role": "R-1",
                }
            )
            _write_json(ws / "facts.json", facts)

            for bullet_text in markers:
                with self.subTest(bullet=bullet_text):
                    cv_data = _make_passing_cv(ws)
                    cv_data["experience"][0]["bullets"].append({"text": bullet_text, "fact_ids": ["F-030"]})
                    _write_json(ws / "cv.json", cv_data)
                    self.assertEqual(cv.check(ws), [])

            # Unmarked approximate figure fails.
            cv_data = _make_passing_cv(ws)
            cv_data["experience"][0]["bullets"].append(
                {"text": "Managed $1.2M budget across ~12 regions.", "fact_ids": ["F-030"]}
            )
            _write_json(ws / "cv.json", cv_data)
            problems = cv.check(ws)
            self.assertTrue(any("$1.2M" in p and "approximate" in p for p in problems), problems)

            # Marker elsewhere in sentence (not right before the approximate number) fails.
            cv_data = _make_passing_cv(ws)
            cv_data["experience"][0]["bullets"].append(
                {"text": "About 12 regions ran on $1.2M budget.", "fact_ids": ["F-030"]}
            )
            _write_json(ws / "cv.json", cv_data)
            problems = cv.check(ws)
            self.assertTrue(any("$1.2M" in p and "approximate" in p for p in problems), problems)

    def test_exact_number_beside_approximate_number_needs_no_marker(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))
            facts.append(
                {
                    "id": "F-031",
                    "text": "Reduced error rate by about 45% across 12 engineers",
                    "source": "user",
                    "status": "confirmed",
                    "quote": "bajamos errores alrededor de 45% con 12 ingenieros",
                    "approximate": True,
                    "role": "R-1",
                }
            )
            _write_json(ws / "facts.json", facts)
            cv_data = _make_passing_cv(ws)
            # 12 is also in cited exact fact F-005, so 12 needs no marker while 45% does.
            cv_data["experience"][0]["bullets"].append(
                {
                    "text": "Led 12 engineers to cut errors by about 45%.",
                    "fact_ids": ["F-005", "F-031"],
                }
            )
            _write_json(ws / "cv.json", cv_data)
            self.assertEqual(cv.check(ws), [])


class PersonalDataRefusalTests(unittest.TestCase):
    def test_personal_data_keys_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            cv_data = _make_passing_cv(ws)
            cv_data["date_of_birth"] = {"text": "1975-01-01", "fact_ids": ["F-001"]}
            cv_data["estado_civil"] = {"text": "Casado", "fact_ids": ["F-001"]}
            cv_data["experience"][0]["passport_no"] = {"text": "AB123456", "fact_ids": ["F-004"]}
            cv_data["summary"]["dni"] = "12345678A"
            _write_json(ws / "cv.json", cv_data)
            problems = cv.check(ws)
            self.assertTrue(any("date of birth" in p.lower() and "date_of_birth" in p for p in problems), problems)
            self.assertTrue(any("marital status" in p.lower() and "estado_civil" in p for p in problems), problems)
            self.assertTrue(any("national id" in p.lower() and "passport_no" in p for p in problems), problems)
            self.assertTrue(any("national id" in p.lower() and "dni" in p for p in problems), problems)

    def test_personal_data_labels_refused_in_english_and_spanish(self) -> None:
        bad_texts = [
            ("summary", "Date of birth: 1975-04-12"),
            ("summary", "DOB 1975-04-12"),
            ("summary", "Born 1975"),
            ("summary", "Fecha de nacimiento: 12/04/1975"),
            ("summary", "Nacido en 1975"),
            ("summary", "Marital status: Married"),
            ("summary", "Estado civil: Soltera"),
            ("contact", "Married"),
            ("summary", "SSN: 123-45-6789"),
            ("summary", "DNI: 12345678A"),
            ("summary", "CURP: ABCD750412HDFRRR01"),
            ("summary", "RFC: ABCD750412123"),
            ("summary", "NIE: X1234567L"),
            ("summary", "Passport no. AB123456"),
        ]
        for target, text in bad_texts:
            with self.subTest(target=target, text=text), tempfile.TemporaryDirectory() as tmp:
                ws = Path(tmp)
                _make_passing_gate(ws)
                facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))
                facts.append(
                    {
                        "id": "F-041",
                        "text": text,
                        "source": "user",
                        "status": "confirmed",
                        "quote": text,
                    }
                )
                _write_json(ws / "facts.json", facts)
                cv_data = _make_passing_cv(ws)
                if target == "contact":
                    cv_data["contact"].append({"text": text, "fact_ids": ["F-041"]})
                else:
                    cv_data["summary"] = {"text": text, "fact_ids": ["F-041"]}
                _write_json(ws / "cv.json", cv_data)
                problems = cv.check(ws)
                self.assertTrue(problems, f"expected refusal for {target}: {text}")

    def test_ordinary_bullets_do_not_trigger_false_alarms(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))
            facts.append(
                {
                    "id": "F-042",
                    "text": "Launched the passport renewal service and married two data platforms; authored RFCs",
                    "source": "user",
                    "status": "confirmed",
                    "quote": "servicio de renovación de pasaportes, integré plataformas y escribí RFCs",
                    "role": "R-1",
                }
            )
            _write_json(ws / "facts.json", facts)
            cv_data = _make_passing_cv(ws)
            cv_data["experience"][0]["bullets"].extend(
                [
                    {"text": "Launched the passport renewal service", "fact_ids": ["F-042"]},
                    {"text": "Married two data platforms", "fact_ids": ["F-042"]},
                    {"text": "Authored architecture RFCs for platform services", "fact_ids": ["F-042"]},
                ]
            )
            _write_json(ws / "cv.json", cv_data)
            self.assertEqual(cv.check(ws), [])

    def test_national_id_topic_passes_but_label_value_or_contact_item_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))
            facts.append(
                {
                    "id": "F-043",
                    "text": "Led the Social Security modernization programme and DNI verification flow",
                    "source": "user",
                    "status": "confirmed",
                    "quote": "modernización de Seguridad Social y verificación de DNI",
                    "role": "R-1",
                }
            )
            _write_json(ws / "facts.json", facts)
            cv_data = _make_passing_cv(ws)
            cv_data["experience"][0]["bullets"].append(
                {"text": "Led the Social Security modernization programme", "fact_ids": ["F-043"]}
            )
            _write_json(ws / "cv.json", cv_data)
            self.assertEqual(cv.check(ws), [])

        for target, bad_text in (
            ("bullet", "Social Security No. 123"),
            ("summary", "Social Security: 123-45-6789"),
            ("contact", "Social Security"),
            ("contact", "123-45-6789"),
            ("contact", "12345678A"),
        ):
            with self.subTest(target=target, text=bad_text), tempfile.TemporaryDirectory() as tmp:
                ws = Path(tmp)
                _make_passing_gate(ws)
                facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))
                facts.append(
                    {
                        "id": "F-044",
                        "text": bad_text,
                        "source": "user",
                        "status": "confirmed",
                        "quote": bad_text,
                        "role": "R-1",
                    }
                )
                _write_json(ws / "facts.json", facts)
                cv_data = _make_passing_cv(ws)
                if target == "contact":
                    cv_data["contact"].append({"text": bad_text, "fact_ids": ["F-044"]})
                elif target == "bullet":
                    cv_data["experience"][0]["bullets"].append({"text": bad_text, "fact_ids": ["F-044"]})
                else:
                    cv_data["summary"] = {"text": bad_text, "fact_ids": ["F-044"]}
                _write_json(ws / "cv.json", cv_data)
                problems = cv.check(ws)
                self.assertTrue(
                    any("national id" in p.lower() for p in problems),
                    f"expected national ID refusal for {target}={bad_text!r}, got {problems}",
                )


class RegressionFindingsTests(unittest.TestCase):
    def test_street_apt_requires_space_or_hash_allowing_united_and_sterling(self) -> None:
        places = ("London, United Kingdom", "New York, United States", "Sterling, VA")
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))
            facts.append(
                {
                    "id": "F-101",
                    "text": "Locations: London, United Kingdom; New York, United States; Sterling, VA",
                    "source": "user",
                    "status": "confirmed",
                    "quote": "London, United Kingdom; New York, United States; Sterling, VA",
                }
            )
            _write_json(ws / "facts.json", facts)
            for place in places:
                with self.subTest(place=place):
                    cv_data = _make_passing_cv(ws)
                    cv_data["contact"][2] = {"text": place, "fact_ids": ["F-101"]}
                    cv_data["experience"][0]["location"] = {"text": place, "fact_ids": ["F-101"]}
                    _write_json(ws / "cv.json", cv_data)
                    self.assertEqual(cv.check(ws), [])

            for apt in ("Apt 4B", "Ste. 200", "Suite #12", "Unit #5", "Unit 9"):
                with self.subTest(apt=apt):
                    cv_data = _make_passing_cv(ws)
                    cv_data["contact"][2] = {"text": f"Sterling, VA {apt}", "fact_ids": ["F-101"]}
                    _write_json(ws / "cv.json", cv_data)
                    problems = cv.check(ws)
                    self.assertTrue(any("street address" in p.lower() for p in problems), problems)

    def test_alphanumeric_tokens_do_not_split_mid_number_and_team12_fails(self) -> None:
        self.assertEqual(cv._extract_numbers("i18n"), [])
        self.assertEqual(cv._extract_numbers("p99"), [("p99"[-2:], {Decimal("99")})])
        self.assertEqual(cv._extract_numbers("Node18"), [("18", {Decimal("18")})])

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))
            facts.extend(
                [
                    {
                        "id": "F-102",
                        "text": "Delivered internationalization, 99th-percentile SLOs, and Node 18 migration",
                        "source": "user",
                        "status": "confirmed",
                        "quote": "internacionalización, percentil 99 y migración a Node 18",
                        "role": "R-1",
                    },
                    {
                        "id": "F-103",
                        "text": "Coordinated 8 services across 9 repositories for 2 squads",
                        "source": "user",
                        "status": "confirmed",
                        "quote": "8 servicios en 9 repositorios para 2 escuadras",
                        "role": "R-1",
                    },
                ]
            )
            _write_json(ws / "facts.json", facts)

            # i18n skipped whole, p99 -> 99, Node18 -> 18 all pass against F-102.
            cv_data = _make_passing_cv(ws)
            cv_data["experience"][0]["bullets"].append(
                {"text": "Shipped i18n, p99 SLOs, and Node18 runtime.", "fact_ids": ["F-102"]}
            )
            _write_json(ws / "cv.json", cv_data)
            self.assertEqual(cv.check(ws), [])

            # p99 and Node18 must NOT yield '9' or '8' against F-103 (which has 8 and 9, not 99 or 18).
            cv_data = _make_passing_cv(ws)
            cv_data["experience"][0]["bullets"].append(
                {"text": "Improved p99 latency on Node18.", "fact_ids": ["F-103"]}
            )
            _write_json(ws / "cv.json", cv_data)
            problems = cv.check(ws)
            self.assertTrue(any("99" in p for p in problems), problems)
            self.assertTrue(any("18" in p for p in problems), problems)

            # 'team12' cited against a fact without 12 (even with 2 present) must fail.
            cv_data = _make_passing_cv(ws)
            cv_data["experience"][0]["bullets"].append(
                {"text": "Led team12 across services.", "fact_ids": ["F-103"]}
            )
            _write_json(ws / "cv.json", cv_data)
            problems = cv.check(ws)
            self.assertTrue(any("12" in p for p in problems), problems)

    def test_ambiguous_separators_units_leading_zeros_and_approximate_sets(self) -> None:
        self.assertEqual(cv._extract_numbers("1.200"), [("1.200", {Decimal("1200"), Decimal("1.2")})])
        self.assertEqual(cv._extract_numbers("1,200"), [("1,200", {Decimal("1200"), Decimal("1.2")})])
        self.assertEqual(cv._extract_numbers("99,995%"), [("99,995%", {Decimal("99995"), Decimal("99.995")})])
        self.assertEqual(cv._extract_numbers("0.500"), [("0.500", {Decimal("0.5")})])
        self.assertEqual(cv._extract_numbers("0.012"), [("0.012", {Decimal("0.012")})])
        self.assertEqual(cv._extract_numbers("0.001"), [("0.001", {Decimal("0.001")})])

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))
            facts.extend(
                [
                    {
                        "id": "F-110",
                        "text": "Processed 1.200 millones in payments, saved 1.200.000 EUR, hit 99,995% uptime, cut builds to 50 min, and tuned 0.012 error threshold",
                        "source": "user",
                        "status": "confirmed",
                        "quote": "1.200 millones en pagos, 1.200.000 EUR, 99,995% uptime, 50 min y 0.012",
                        "role": "R-1",
                    },
                    {
                        "id": "F-111",
                        "text": "Handled ~1.200 millones in archival records",
                        "source": "user",
                        "status": "confirmed",
                        "quote": "unos 1.200 millones de registros",
                        "approximate": True,
                        "role": "R-1",
                    },
                ]
            )
            _write_json(ws / "facts.json", facts)

            cv_data = _make_passing_cv(ws)
            cv_data["experience"][0]["bullets"].extend(
                [
                    {
                        "text": "Processed $1.2B in payments and saved 1,2 M€ at 99.995% uptime.",
                        "fact_ids": ["F-110"],
                    },
                    {
                        "text": "Cut build duration to 50m with 0,012 error threshold.",
                        "fact_ids": ["F-110"],
                    },
                    {
                        "text": "Archived about $1.2B records.",
                        "fact_ids": ["F-111"],
                    },
                ]
            )
            _write_json(ws / "cv.json", cv_data)
            self.assertEqual(cv.check(ws), [])

            # Leading zero 0.012 must not authorize integer 12, and approximate set without marker must fail.
            cv_data = _make_passing_cv(ws)
            cv_data["experience"][0]["bullets"].extend(
                [
                    {"text": "Tuned 12 error thresholds.", "fact_ids": ["F-110"]},
                    {"text": "Archived $1.2B records.", "fact_ids": ["F-111"]},
                ]
            )
            _write_json(ws / "cv.json", cv_data)
            problems = cv.check(ws)
            self.assertTrue(any("number '12'" in p for p in problems), problems)
            self.assertTrue(any("$1.2B" in p and "approximate" in p for p in problems), problems)

    def test_contact_phones_separated_by_slash_do_not_merge(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))
            for f in facts:
                if f["id"] == "F-002":
                    f["source"] = "user"
                    f["text"] = "Tel: +34 612 345 678 / +44 20 7946 0958 | elena.morales@example.com | Madrid, Spain"
                    f["quote"] = "Tel: +34 612 345 678 / +44 20 7946 0958"
            _write_json(ws / "facts.json", facts)

            cv_data = _make_passing_cv(ws)
            cv_data["contact"][0] = {"text": "+34 612-34-56-78", "fact_ids": ["F-002"]}
            _write_json(ws / "cv.json", cv_data)
            self.assertEqual(cv.check(ws), [])

    def test_month_dot_year_dates_match_slash_dates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))
            facts.append(
                {
                    "id": "F-120",
                    "text": "Senior Platform Engineer at Northwind Labs, 01/2020 a 12/2024",
                    "source": "user",
                    "status": "confirmed",
                    "quote": "01/2020 a 12/2024",
                    "role": "R-1",
                }
            )
            _write_json(ws / "facts.json", facts)

            cv_data = _make_passing_cv(ws)
            cv_data["experience"][0]["dates"] = {"text": "01.2020 – 12.2024", "fact_ids": ["F-120"]}
            _write_json(ws / "cv.json", cv_data)
            self.assertEqual(cv.check(ws), [])

            cv_data["experience"][0]["dates"] = {"text": "02.2020 – 12.2024", "fact_ids": ["F-120"]}
            _write_json(ws / "cv.json", cv_data)
            problems = cv.check(ws)
            self.assertTrue(any("02" in p for p in problems), problems)

    def test_spanish_blvd_and_short_education_years_caught(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))
            facts.append(
                {
                    "id": "F-130",
                    "text": "Blvd. Manuel Ávila Camacho 40, CDMX; UPM",
                    "source": "user",
                    "status": "confirmed",
                    "quote": "Blvd. Manuel Ávila Camacho 40, CDMX; UPM",
                }
            )
            _write_json(ws / "facts.json", facts)

            cv_data = _make_passing_cv(ws)
            cv_data["contact"].append(
                {"text": "Blvd. Manuel Ávila Camacho 40, CDMX", "fact_ids": ["F-130"]}
            )
            cv_data["education"] = [
                {"text": "UPM ('14)", "fact_ids": ["F-130"]},
                {"text": "Ingeniería Informática, Promoción 14", "fact_ids": ["F-130"]},
            ]
            _write_json(ws / "cv.json", cv_data)
            problems = cv.check(ws)
            self.assertTrue(any("contact[3]" in p and "street address" in p.lower() for p in problems), problems)
            self.assertTrue(any("education[0]" in p and "year" in p.lower() for p in problems), problems)
            self.assertTrue(any("education[1]" in p and "year" in p.lower() for p in problems), problems)


def _make_passing_changes(ws: Path) -> list[dict[str, object]]:
    entries: list[dict[str, object]] = [
        {
            "type": "changed",
            "section": "Header",
            "before": "Elena Morales",
            "after": "ELENA MORALES",
            "reason": "Uppercase display name in header",
            "fact_ids": ["F-001"],
        },
        {
            "type": "changed",
            "section": "Contact",
            "before": "Tel: +34 612-34-56-78 | elena.morales@example.com | Madrid, Spain",
            "after": "+34 (612) 345.678\nelena.morales@example.com\nMadrid, Spain",
            "reason": "Clean structured contact items without Tel label",
            "fact_ids": ["F-002"],
        },
        {
            "type": "added",
            "section": "Header",
            "before": "",
            "after": "Senior Platform Engineer\nPlatform engineer managing $1.2M cloud infrastructure across 12 engineers.",
            "reason": "Added target headline and scoped summary from interview",
            "fact_ids": ["F-004", "F-005"],
        },
        {
            "type": "added",
            "section": "Key Impact",
            "before": "",
            "after": "Reduced deploy latency by 30 % on $1.2 million platform spend",
            "reason": "Surfaced top quantified result",
            "fact_ids": ["F-005"],
        },
        {
            "type": "changed",
            "section": "Experience",
            "before": "Senior Platform Engineer — Northwind Labs (2021 - 2025)",
            "after": "senior platform engineer\nNorthwind Labs\nMadrid, Spain\n2021 – 2025",
            "reason": "Structured role header fields",
            "fact_ids": ["F-002", "F-004"],
        },
        {
            "type": "changed",
            "section": "Experience",
            "before": "Managed cloud billing of $1,200,000 and cut deploy latency by\n   30 % across services.",
            "after": "Oversaw 1.200.000 USD cloud budget for 12 engineers and cut latency 30%.",
            "reason": "Added confirmed team size of 12 engineers",
            "fact_ids": ["F-005"],
        },
        {
            "type": "changed",
            "section": "Skills",
            "before": "Skills: Python, Kubernetes, Terraform",
            "after": "Python, Kubernetes, Terraform",
            "reason": "Removed redundant inline label under section heading",
            "fact_ids": ["F-006"],
        },
        {
            "type": "kept",
            "section": "Education",
            "before": "B.S. Computer Science, Universidad Autónoma de Madrid",
            "after": "B.S. Computer Science, Universidad Autónoma de Madrid",
        },
    ]
    _write_json(ws / "changes.json", entries)
    return entries


class RenderTests(unittest.TestCase):
    def test_one_page_success_all_sections_in_reading_order(self) -> None:
        import pypdf

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))
            facts.extend(
                [
                    {
                        "id": "F-020",
                        "text": "Earlier: Systems Administrator at IberCloud (2016 – 2021)",
                        "source": "user",
                        "status": "confirmed",
                        "quote": "antes Systems Administrator en IberCloud 2016 a 2021",
                    },
                    {
                        "id": "F-021",
                        "text": "Certified Kubernetes Administrator (CKA)",
                        "source": "user",
                        "status": "confirmed",
                        "quote": "tengo Certified Kubernetes Administrator (CKA)",
                    },
                    {
                        "id": "F-022",
                        "text": "Spanish (Native) and English (Fluent)",
                        "source": "user",
                        "status": "confirmed",
                        "quote": "español nativo e inglés fluido",
                    },
                ]
            )
            _write_json(ws / "facts.json", facts)
            cv_data = _make_passing_cv(ws)
            cv_data["earlier_career"] = {
                "text": "Systems Administrator — IberCloud (2016 – 2021)",
                "fact_ids": ["F-020"],
            }
            cv_data["certifications"] = [
                {"text": "Certified Kubernetes Administrator (CKA)", "fact_ids": ["F-021"]}
            ]
            cv_data["languages"] = [
                {"text": "Spanish (Native)", "fact_ids": ["F-022"]},
                {"text": "English (Fluent)", "fact_ids": ["F-022"]},
            ]
            _write_json(ws / "cv.json", cv_data)

            proc = subprocess.run(
                [sys.executable, str(Path(cv.__file__).resolve()), "render", str(ws)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            out_pdf = ws / "elena_morales_cv.pdf"
            self.assertTrue(out_pdf.is_file())

            reader = pypdf.PdfReader(str(out_pdf))
            self.assertEqual(len(reader.pages), 1)
            self.assertEqual(len(reader.pages[0].images), 0)
            norm = " ".join((reader.pages[0].extract_text() or "").split())

            ordered_expected = [
                "ELENA MORALES",
                "+34 (612) 345.678",
                "elena.morales@example.com",
                "Madrid, Spain",
                "Senior Platform Engineer",
                "SUMMARY",
                "Platform engineer managing $1.2M cloud infrastructure across 12 engineers.",
                "KEY IMPACT",
                "Reduced deploy latency by 30 % on $1.2 million platform spend",
                "EXPERIENCE",
                "senior platform engineer",
                "Northwind Labs",
                "Madrid, Spain",
                "2021 – 2025",
                "Oversaw 1.200.000 USD cloud budget for 12 engineers and cut latency 30%.",
                "EARLIER CAREER",
                "Systems Administrator — IberCloud (2016 – 2021)",
                "SKILLS",
                "Python, Kubernetes, Terraform",
                "EDUCATION",
                "B.S. Computer Science, Universidad Autónoma de Madrid",
                "CERTIFICATIONS",
                "Certified Kubernetes Administrator (CKA)",
                "LANGUAGES",
                "Spanish (Native)",
                "English (Fluent)",
            ]
            cursor = 0
            for token in ordered_expected:
                idx = norm.find(token, cursor)
                self.assertNotEqual(idx, -1, f"missing '{token}' after offset {cursor} in: {norm}")
                cursor = idx + len(token)

    def test_role_header_is_bold_with_comma_and_fonts_are_embedded_when_available(self) -> None:
        import pypdf

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            _make_passing_cv(ws)
            self.assertEqual(cv.render(ws), [])
            page = pypdf.PdfReader(str(ws / "elena_morales_cv.pdf")).pages[0]
            fonts_by_text: dict[str, str] = {}
            page.extract_text(visitor_text=lambda text, _cm, _tm, font, _size: fonts_by_text.__setitem__(
                text.strip(), str((font or {}).get("/BaseFont", ""))))
            header = next(t for t in fonts_by_text if t.startswith("senior platform engineer, Northwind Labs"))
            self.assertIn("Bold", fonts_by_text[header])
            if cv._select_fonts("Elena", [])[0] != "Helvetica":
                self.assertFalse([f for f in fonts_by_text.values() if "Helvetica" in f])

    def test_skill_groups_take_a_line_each_and_flat_skills_and_languages_are_joined(self) -> None:
        import pypdf

        def lines(skills: list[str]) -> list[str]:
            with tempfile.TemporaryDirectory() as tmp:
                ws = Path(tmp)
                _make_passing_gate(ws)
                _make_passing_cv(ws)
                data = json.loads((ws / "cv.json").read_text(encoding="utf-8"))
                data["skills"] = [{"text": t, "fact_ids": ["F-006"]} for t in skills]
                data["languages"] = [{"text": t, "fact_ids": ["F-006"]} for t in ("English: native", "Spanish: fluent")]
                _write_json(ws / "cv.json", data)
                self.assertEqual(cv.render(ws), [])
                pages = pypdf.PdfReader(str(ws / "elena_morales_cv.pdf")).pages
                self.assertEqual(len(pages), 1)
                return [" ".join(ln.split()) for ln in pages[0].extract_text().splitlines()]

        grouped = lines(["Code: Python", "Platform and cloud: Kubernetes, Terraform"])
        self.assertIn("Code: Python", grouped)
        self.assertIn("Platform and cloud: Kubernetes, Terraform", grouped)
        self.assertIn("English: native \u00b7 Spanish: fluent", grouped)
        long_skill = "Design of internal platforms for many product teams"
        self.assertTrue(any(ln.startswith(f"{long_skill} \u00b7 Python") for ln in lines([long_skill, "Python"])))

    def test_font_with_real_bold_wins_over_regular_only_font(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("Arial.ttf", "Verdana.ttf", "Verdana_Bold.ttf", "Tahoma.ttf", "Tahomabd.ttf"):
                (Path(tmp) / name).write_bytes(b"")
            needed = {ord(ch) for ch in "\u0141ukasz"}
            with mock.patch.object(cv, "TTF_SEARCH_DIRS", (tmp,)), mock.patch.object(cv, "_ttf_cmap", return_value=frozenset(needed)), \
                    mock.patch.object(cv.ttfonts, "TTFont") as font, mock.patch.object(cv.pdfmetrics, "registerFont"), \
                    mock.patch.object(cv.pdfmetrics, "registerFontFamily"):
                self.assertIsNotNone(cv._select_fonts("\u0141ukasz", []))
            self.assertEqual([Path(c.args[1]).name for c in font.call_args_list], ["Verdana.ttf", "Verdana_Bold.ttf"])
            with mock.patch.object(cv, "_ttf_cmap", return_value=frozenset(needed)):
                self.assertEqual(cv._bold_sibling(Path(tmp) / "Tahoma.ttf", needed), Path(tmp) / "Tahomabd.ttf")
                self.assertIsNone(cv._bold_sibling(Path(tmp) / "Arial.ttf", needed))

    def test_warns_when_no_embeddable_bold_font_exists(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            _make_passing_cv(ws)
            err = io.StringIO()
            with mock.patch.object(cv, "TTF_SEARCH_DIRS", ()), contextlib.redirect_stderr(err):
                self.assertEqual(cv.render(ws), [])
            self.assertIn("warning: fonts:", err.getvalue())
            self.assertTrue((ws / "elena_morales_cv.pdf").is_file())

    def test_overflow_fails_names_lines_to_cut_and_removes_older_pdf(self) -> None:
        import re as _re

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            cv_data = _make_passing_cv(ws)
            stale_pdf = ws / "elena_morales_cv.pdf"
            stale_pdf.write_bytes(b"%PDF-1.4 stale\n")

            cv_data["experience"][0]["bullets"] = [
                {
                    "text": (
                        "Oversaw 1.200.000 USD cloud budget for 12 engineers and cut latency 30% "
                        "across distributed production clusters and regional availability zones."
                    ),
                    "fact_ids": ["F-005"],
                }
                for _ in range(38)
            ]
            _write_json(ws / "cv.json", cv_data)

            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                rc = cv.main(["render", str(ws)])
            self.assertEqual(rc, 1)
            stderr = err.getvalue()
            self.assertNotIn("Traceback", stderr)
            self.assertRegex(stderr, _re.compile(r"cut at least \d+ lines?", _re.IGNORECASE))
            self.assertFalse(stale_pdf.exists())
            self.assertEqual(list(ws.glob("*.pdf")), [])

    def test_accents_spanish_headings_and_ttf_fallback(self) -> None:
        import pypdf

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            cfg = json.loads((ws / "config.json").read_text(encoding="utf-8"))
            cfg["cv_language"] = "es"
            cfg["paper"] = "Letter"
            _write_json(ws / "config.json", cfg)

            facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))
            facts[0]["text"] = "Nombre completo: Íñigo Núñez-Ávila"
            facts[0]["source"] = "user"
            facts[0]["quote"] = "Íñigo Núñez-Ávila"
            facts.append(
                {
                    "id": "F-025",
                    "text": "Colaboró con Łukasz Čapek en Zürich ahorrando €1.200.000",
                    "source": "user",
                    "status": "confirmed",
                    "quote": "con Łukasz Čapek en Zürich ahorramos €1.200.000",
                    "role": "R-1",
                }
            )
            _write_json(ws / "facts.json", facts)

            cv_data = _make_passing_cv(ws)
            cv_data["name"] = {"text": "Íñigo Núñez-Ávila", "fact_ids": ["F-001"]}
            cv_data["experience"][0]["bullets"].append(
                {
                    "text": "Colaboró con Łukasz Čapek en Zürich ahorrando €1.200.000.",
                    "fact_ids": ["F-025"],
                }
            )
            _write_json(ws / "cv.json", cv_data)

            self.assertEqual(cv.render(ws), [])
            out_pdf = ws / "inigo_nunez_avila_cv.pdf"
            self.assertTrue(out_pdf.is_file())
            reader = pypdf.PdfReader(str(out_pdf))
            self.assertEqual(len(reader.pages), 1)
            extracted = " ".join((reader.pages[0].extract_text() or "").split())
            for expected in ("Íñigo Núñez-Ávila", "RESUMEN", "EXPERIENCIA", "EDUCACIÓN", "Łukasz Čapek", "Zürich", "€1.200.000"):
                self.assertIn(expected, extracted)

    def test_unencodable_characters_fail_naming_characters_and_leave_no_pdf(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))
            facts.append(
                {
                    "id": "F-026",
                    "text": "Launched rocket \U0001F680 platform",
                    "source": "user",
                    "status": "confirmed",
                    "quote": "plataforma \U0001F680",
                    "role": "R-1",
                }
            )
            _write_json(ws / "facts.json", facts)
            cv_data = _make_passing_cv(ws)
            cv_data["summary"] = {"text": "Launched rocket \U0001F680 platform", "fact_ids": ["F-026"]}
            _write_json(ws / "cv.json", cv_data)

            stale_pdf = ws / "elena_morales_cv.pdf"
            stale_pdf.write_bytes(b"%PDF-1.4 old\n")

            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                rc = cv.main(["render", str(ws)])
            self.assertEqual(rc, 1)
            self.assertIn("U+1F680", err.getvalue())
            self.assertIn("\U0001F680", err.getvalue())
            self.assertFalse(stale_pdf.exists())

    def test_reportlab_markup_characters_escaped_cleanly(self) -> None:
        import pypdf

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            tricky = "Hardened <script>evil()</script> & <b>XML</b> 'quotes' \"tags\""
            facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))
            facts.append(
                {
                    "id": "F-027",
                    "text": tricky,
                    "source": "user",
                    "status": "confirmed",
                    "quote": tricky,
                    "role": "R-1",
                }
            )
            _write_json(ws / "facts.json", facts)
            cv_data = _make_passing_cv(ws)
            cv_data["summary"] = {"text": tricky, "fact_ids": ["F-027"]}
            _write_json(ws / "cv.json", cv_data)

            self.assertEqual(cv.render(ws), [])
            reader = pypdf.PdfReader(str(ws / "elena_morales_cv.pdf"))
            extracted = " ".join((reader.pages[0].extract_text() or "").split())
            self.assertIn(tricky, extracted)

    def test_render_refuses_when_check_fails_or_cv_json_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            # Gate passes, but cv.json is missing -> render must refuse.
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                rc = cv.main(["render", str(ws)])
            self.assertEqual(rc, 1)
            self.assertIn("cv.json", err.getvalue())

            # Now write cv.json + an older PDF, then break check (empty readback_quote).
            _make_passing_cv(ws)
            stale_pdf = ws / "elena_morales_cv.pdf"
            stale_pdf.write_bytes(b"%PDF-1.4 old\n")
            cfg = json.loads((ws / "config.json").read_text(encoding="utf-8"))
            cfg["readback_quote"] = ""
            _write_json(ws / "config.json", cfg)

            err2 = io.StringIO()
            with contextlib.redirect_stderr(err2):
                rc2 = cv.main(["render", str(ws)])
            self.assertEqual(rc2, 1)
            self.assertIn("readback_quote", err2.getvalue())
            self.assertFalse(stale_pdf.exists())


class DiffTests(unittest.TestCase):
    def test_diff_success_self_contained_labels_quotes_and_removed_section(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            orig = (ws / "original.md").read_text(encoding="utf-8")
            (ws / "original.md").write_text(orig + "References available upon request\n", encoding="utf-8")
            _make_passing_cv(ws)
            changes = _make_passing_changes(ws)
            changes.append(
                {
                    "type": "removed",
                    "section": "Footer",
                    "before": "References available upon request",
                    "after": "",
                    "reason": "Boilerplate line wastes space on a senior CV",
                }
            )
            _write_json(ws / "changes.json", changes)

            rc = cv.main(["diff", str(ws)])
            self.assertEqual(rc, 0)
            out_html = ws / "elena_morales_cv_changes.html"
            self.assertTrue(out_html.is_file())
            doc_es = out_html.read_text(encoding="utf-8")

            self.assertIn("Cambios del CV", doc_es)
            self.assertIn("Información nueva de tus respuestas", doc_es)
            self.assertIn("gestioné 1.200.000 dólares y bajamos latencia un 30 % para 12 ingenieros", doc_es)
            self.assertIn("Eliminado del CV original", doc_es)
            self.assertIn("<del>", doc_es)
            self.assertIn("<ins>", doc_es)
            self.assertIn("width=device-width, initial-scale=1", doc_es)
            self.assertIn("prefers-color-scheme:dark", doc_es)
            self.assertNotIn("<script", doc_es.lower())
            self.assertNotIn("http://", doc_es.lower())
            self.assertNotIn("https://", doc_es.lower())
            self.assertNotIn("<link", doc_es.lower())

            # Switch chat_language to English and verify English labels.
            cfg = json.loads((ws / "config.json").read_text(encoding="utf-8"))
            cfg["chat_language"] = "en"
            _write_json(ws / "config.json", cfg)
            self.assertEqual(cv.main(["diff", str(ws)]), 0)
            doc_en = out_html.read_text(encoding="utf-8")
            self.assertIn("CV Changes", doc_en)
            self.assertIn("New information from your answers", doc_en)
            self.assertIn("Removed from Original CV", doc_en)

    def test_diff_escapes_script_tags_from_every_input_field(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            cfg = json.loads((ws / "config.json").read_text(encoding="utf-8"))
            cfg["readback_quote"] = "Confirmed <script>cfg()</script>"
            _write_json(ws / "config.json", cfg)

            orig = (ws / "original.md").read_text(encoding="utf-8")
            (ws / "original.md").write_text(
                orig.replace("Elena Morales", "Elena Morales <script>name()</script>")
                + "Legacy <script>removed()</script>\n",
                encoding="utf-8",
            )

            facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))
            facts[0]["text"] = "Full name is Elena Morales <script>name()</script>"
            facts[0]["quote"] = "Elena Morales <script>name()</script>"
            facts.append(
                {
                    "id": "F-<script>fid()</script>",
                    "text": "Built <script>after()</script> tooling",
                    "source": "user",
                    "status": "confirmed",
                    "quote": "construí <script>quote()</script>",
                    "role": "R-1",
                }
            )
            _write_json(ws / "facts.json", facts)

            cv_data = _make_passing_cv(ws)
            cv_data["name"] = {"text": "Elena Morales <script>name()</script>", "fact_ids": ["F-001"]}
            cv_data["experience"][0]["bullets"].append(
                {"text": "Built <script>after()</script> tooling", "fact_ids": ["F-<script>fid()</script>"]}
            )
            _write_json(ws / "cv.json", cv_data)

            changes = _make_passing_changes(ws)
            changes[0] = {
                "type": "changed",
                "section": "Header <script>sec()</script>",
                "before": "Elena Morales <script>name()</script>",
                "after": "Elena Morales <script>name()</script>",
                "reason": "Reason <script>reason()</script>",
                "fact_ids": ["F-001"],
            }
            changes.append(
                {
                    "type": "added",
                    "section": "Experience <script>expsec()</script>",
                    "before": "",
                    "after": "Built <script>after()</script> tooling",
                    "reason": "Added <script>addreason()</script>",
                    "fact_ids": ["F-<script>fid()</script>"],
                }
            )
            changes.append(
                {
                    "type": "removed",
                    "section": "Old <script>remsec()</script>",
                    "before": "Legacy <script>removed()</script>",
                    "after": "",
                    "reason": "Cut <script>remreason()</script>",
                }
            )
            _write_json(ws / "changes.json", changes)

            self.assertEqual(cv.diff(ws), [])
            html_files = list(ws.glob("*_cv_changes.html"))
            self.assertEqual(len(html_files), 1)
            doc = html_files[0].read_text(encoding="utf-8")
            self.assertNotIn("<script", doc.lower())
            for marker in ("name()", "sec()", "reason()", "after()", "quote()", "removed()", "remreason()"):
                self.assertIn(f"&lt;script&gt;{marker}&lt;/script&gt;", doc)

    def test_uncovered_original_line_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            orig = (ws / "original.md").read_text(encoding="utf-8")
            (ws / "original.md").write_text(orig + "Uncovered legacy bullet line\n", encoding="utf-8")
            _make_passing_cv(ws)
            _make_passing_changes(ws)

            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                rc = cv.main(["diff", str(ws)])
            self.assertEqual(rc, 1)
            self.assertIn("Uncovered legacy bullet line", err.getvalue())
            self.assertEqual(list(ws.glob("*_cv_changes.html")), [])

    def test_uncovered_cv_item_and_unknown_lines_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            _make_passing_cv(ws)
            changes = _make_passing_changes(ws)
            # Drop the Skills entry so cv.json skills[0] is uncovered, while keeping original line covered as removed.
            changes[6] = {
                "type": "removed",
                "section": "Skills",
                "before": "Skills: Python, Kubernetes, Terraform",
                "after": "",
                "reason": "Testing uncovered CV item",
            }
            _write_json(ws / "changes.json", changes)

            problems = cv.diff(ws)
            self.assertTrue(any("Python, Kubernetes, Terraform" in p and "cv.json" in p for p in problems), problems)

            # Fabricated line in neither file is also refused.
            changes = _make_passing_changes(ws)
            changes.append(
                {
                    "type": "removed",
                    "section": "Fake",
                    "before": "Line that never existed in original.md",
                    "after": "",
                    "reason": "Bogus",
                }
            )
            _write_json(ws / "changes.json", changes)
            problems2 = cv.diff(ws)
            self.assertTrue(any("Line that never existed" in p for p in problems2), problems2)

    def test_diff_refuses_when_check_fails_or_cv_json_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            _make_passing_changes(ws)
            # cv.json missing
            self.assertEqual(cv.main(["diff", str(ws)]), 1)

            # cv.json present, stale HTML present, check fails
            _make_passing_cv(ws)
            stale_html = ws / "elena_morales_cv_changes.html"
            stale_html.write_text("<html>stale</html>", encoding="utf-8")
            cfg = json.loads((ws / "config.json").read_text(encoding="utf-8"))
            cfg["readback_quote"] = "  "
            _write_json(ws / "config.json", cfg)

            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                rc = cv.main(["diff", str(ws)])
            self.assertEqual(rc, 1)
            self.assertIn("readback_quote", err.getvalue())
            self.assertFalse(stale_html.exists())


if __name__ == "__main__":
    unittest.main()
