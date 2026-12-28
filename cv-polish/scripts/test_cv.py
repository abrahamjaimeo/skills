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
                {"paper": "", "cv_language": "", "chat_language": "", "readback_quote": ""},
            )
            self.assertEqual((ws / "original.md").read_text(encoding="utf-8"), "")
            self.assertEqual(json.loads((ws / "facts.json").read_text(encoding="utf-8")), [])
            self.assertEqual(json.loads((ws / "gaps.json").read_text(encoding="utf-8")), [])

            # Starter workspace must fail the gate on each empty config setting as well as empty intake files.
            problems = cv.check(ws)
            for key in ("paper", "cv_language", "chat_language", "readback_quote"):
                self.assertTrue(any(key in p for p in problems), f"missing problem for {key}: {problems}")
            self.assertTrue(any("facts.json" in p for p in problems))
            self.assertTrue(any("gaps.json" in p for p in problems))

    def test_init_empty_settings_block_gate_until_each_is_set(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "gate_cfg"
            cv.init(ws)
            starter_cfg = json.loads((ws / "config.json").read_text(encoding="utf-8"))
            _make_passing_gate(ws)
            starter_cfg["readback_quote"] = "Confirmado."
            _write_json(ws / "config.json", starter_cfg)

            p0 = cv.check(ws)
            self.assertEqual(len(p0), 3, p0)
            for key in ("paper", "cv_language", "chat_language"):
                self.assertTrue(any(key in p for p in p0), p0)

            starter_cfg["paper"] = "A4"
            _write_json(ws / "config.json", starter_cfg)
            p1 = cv.check(ws)
            self.assertEqual(len(p1), 2, p1)
            self.assertFalse(any("paper" in p for p in p1), p1)

            starter_cfg["cv_language"] = "en"
            _write_json(ws / "config.json", starter_cfg)
            p2 = cv.check(ws)
            self.assertEqual(len(p2), 1, p2)
            self.assertTrue(any("chat_language" in p for p in p2), p2)

            starter_cfg["chat_language"] = "es"
            _write_json(ws / "config.json", starter_cfg)
            self.assertEqual(cv.check(ws), [])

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
                    "cv_language": "de",
                    "chat_language": "fr",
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

            _write_json(
                ws / "config.json",
                {
                    "paper": "A4",
                    "cv_language": "fr",
                    "chat_language": "es",
                    "readback_quote": "Sí, confirmado.",
                },
            )
            self.assertEqual(cv.check(ws), [])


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

    def test_approximate_bounded_numbers_accepted_and_mismatched_refused(self) -> None:
        passing_cases = [
            ("~3 minutes to <5 seconds", "Cut load time from ~3 minutes to <5 seconds", "en"),
            ("~3 minutes to <5 seconds", "Cut it from about 3 minutes to under 5 seconds", "en"),
            ("under 5 seconds", "Runs in about 5 seconds", "en"),
            ("less than 5 seconds", "Runs in < 5 seconds", "en"),
            ("fewer than 40 people", "Led under 40 people", "en"),
            ("over $2M", "Saved over $2M", "en"),
            ("más de 2 millones de euros", "Saved more than €2M", "en"),
            ("<5%", "Error rate under 5%", "en"),
            ("menos de 5 segundos", "Runs in under 5 seconds", "en"),
            ("más de 40 personas", "Equipo de más de 40 personas", "es"),
            ("mas de 40 personas", "Equipo de más de 40 personas", "es"),
            ("plus de 40 personnes", "Équipe de plus de 40 personnes", "fr"),
            ("moins de 5 secondes", "Temps sous contrôle en moins de 5 secondes", "fr"),
            ("plus d'1 million d'euros", "Budget de plus de 1 M€", "fr"),
        ]
        failing_cases = [
            ("about 5 seconds", "Runs in under 5 seconds", "en", "5"),
            ("under 5 seconds", "Runs in over 5 seconds", "en", "5"),
            ("more than 40 people", "Led fewer than 40 people", "en", "40"),
            ("under 5 seconds", "Runs in 5 seconds", "en", "5"),
            ("plus de 40 personnes", "Équipe de moins de 40 personnes", "fr", "40"),
            ("más de 10 años, unas 40 personas", "Más de 10 años con 40 personas", "es", "40"),
            ("over 10 years, about 40 people", "Over 40 people", "en", "40"),
            ("no less than 40", "Less than 40 people", "en", "40"),
            ("no menos de 40", "Menos de 40 personas", "es", "40"),
            ("pas plus de 40 personnes", "Équipe de plus de 40 personnes", "fr", "40"),
            ("about 40 people", "Handover 40 people", "en", "40"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            base_facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))
            base_cfg = json.loads((ws / "config.json").read_text(encoding="utf-8"))

            for fact_txt, item_txt, lang in passing_cases:
                with self.subTest(kind="pass", fact=fact_txt, item=item_txt, lang=lang):
                    cfg = dict(base_cfg, cv_language=lang)
                    _write_json(ws / "config.json", cfg)
                    _write_json(
                        ws / "facts.json",
                        base_facts
                        + [
                            {
                                "id": "F-032",
                                "text": fact_txt,
                                "source": "user",
                                "status": "confirmed",
                                "quote": fact_txt,
                                "approximate": True,
                                "role": "R-1",
                            }
                        ],
                    )
                    cv_data = _make_passing_cv(ws)
                    cv_data["experience"][0]["bullets"].append({"text": item_txt, "fact_ids": ["F-032"]})
                    _write_json(ws / "cv.json", cv_data)
                    with contextlib.redirect_stderr(io.StringIO()):
                        self.assertEqual(cv.check(ws), [])

            for fact_txt, item_txt, lang, num_tok in failing_cases:
                with self.subTest(kind="fail", fact=fact_txt, item=item_txt, lang=lang):
                    cfg = dict(base_cfg, cv_language=lang)
                    _write_json(ws / "config.json", cfg)
                    _write_json(
                        ws / "facts.json",
                        base_facts
                        + [
                            {
                                "id": "F-032",
                                "text": fact_txt,
                                "source": "user",
                                "status": "confirmed",
                                "quote": fact_txt,
                                "approximate": True,
                                "role": "R-1",
                            }
                        ],
                    )
                    cv_data = _make_passing_cv(ws)
                    cv_data["experience"][0]["bullets"].append({"text": item_txt, "fact_ids": ["F-032"]})
                    _write_json(ws / "cv.json", cv_data)
                    with contextlib.redirect_stderr(io.StringIO()):
                        problems = cv.check(ws)
                    self.assertTrue(
                        any(num_tok in p and "approximate" in p for p in problems),
                        (fact_txt, item_txt, problems),
                    )

            # Facts without approximate=true keep existing behavior even when bounded.
            _write_json(ws / "config.json", base_cfg)
            _write_json(
                ws / "facts.json",
                base_facts
                + [
                    {
                        "id": "F-033",
                        "text": "Cut latency to under 5 seconds for 40 users",
                        "source": "user",
                        "status": "confirmed",
                        "quote": "under 5 seconds for 40 users",
                        "role": "R-1",
                    }
                ],
            )
            cv_data = _make_passing_cv(ws)
            cv_data["experience"][0]["bullets"].append(
                {"text": "Cut latency to 5 seconds for 40 users.", "fact_ids": ["F-033"]}
            )
            _write_json(ws / "cv.json", cv_data)
            with contextlib.redirect_stderr(io.StringIO()):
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

    def test_diff_does_not_repeat_an_answer_that_is_the_fact_text(self) -> None:
        entry = {"type": "added", "section": "Skills", "before": "", "after": "SQL", "reason": "r", "fact_ids": ["F-1", "F-2"]}
        facts = {
            "F-1": {"id": "F-1", "text": "Uses SQL", "source": "user", "quote": "Uses SQL"},
            "F-2": {"id": "F-2", "text": "Uses SQL weekly", "source": "user", "quote": "ok"},
        }
        page = cv._build_diff_html("Elena Morales", "en", [entry], facts)
        self.assertIn("<blockquote>“Uses SQL”</blockquote>", page)
        self.assertIn("<b>Uses SQL weekly:</b> “ok”", page)

    def test_street_with_the_number_last_is_refused_in_contact(self) -> None:
        for text, refused in (
            ("Rue du Lac 5, Lausanne", True),
            ("Avenue de la Paix 12, Genève", True),
            ("Lausanne, Suisse", False),
            ("+41 21 555 01 02", False),
        ):
            with self.subTest(text=text):
                self.assertEqual(bool(cv._has_street_address(text)), refused)

    def test_french_patterns_leave_english_phrases_alone(self) -> None:
        for fact, item in (
            ("Managed 40 medical doctors", "Managed 40 MDs"),
            ("Opened 3 avenue stores", "Opened 3 avenue stores"),
        ):
            with self.subTest(item=item), tempfile.TemporaryDirectory() as tmp:
                ws = Path(tmp)
                _make_passing_gate(ws)
                _make_passing_cv(ws)
                facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))
                facts.append({"id": "F-900", "text": fact, "source": "user", "status": "confirmed", "quote": fact})
                _write_json(ws / "facts.json", facts)
                data = json.loads((ws / "cv.json").read_text(encoding="utf-8"))
                data["experience"][0]["bullets"].append({"text": item, "fact_ids": ["F-900"]})
                _write_json(ws / "cv.json", data)
                self.assertEqual(cv.check(ws), [])

    def test_failed_render_keeps_a_copy_the_user_renamed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            _make_passing_cv(ws)
            self.assertEqual(cv.render(ws), [])
            made = ws / "elena_morales_cv.pdf"
            (ws / "final.pdf").write_bytes(made.read_bytes())
            (ws / "cv.json").write_text("{", encoding="utf-8")
            self.assertTrue(cv.render(ws))
            self.assertFalse(made.exists())
            self.assertTrue((ws / "final.pdf").is_file())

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
            self.assertEqual(cv.render(ws), [])
            stale_pdf = ws / "elena_morales_cv.pdf"
            self.assertTrue(stale_pdf.is_file())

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
            self.assertEqual(cv.render(ws), [])
            stale_pdf = ws / "elena_morales_cv.pdf"
            self.assertTrue(stale_pdf.is_file())
            cv_data["summary"] = {"text": "Launched rocket \U0001F680 platform", "fact_ids": ["F-026"]}
            _write_json(ws / "cv.json", cv_data)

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

            # Now write cv.json + render an older PDF, then break check (empty readback_quote).
            _make_passing_cv(ws)
            self.assertEqual(cv.render(ws), [])
            stale_pdf = ws / "elena_morales_cv.pdf"
            self.assertTrue(stale_pdf.is_file())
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

            # cv.json present, stale HTML rendered by cv.py present, check fails
            _make_passing_cv(ws)
            self.assertEqual(cv.diff(ws), [])
            stale_html = ws / "elena_morales_cv_changes.html"
            self.assertTrue(stale_html.is_file())
            cfg = json.loads((ws / "config.json").read_text(encoding="utf-8"))
            cfg["readback_quote"] = "  "
            _write_json(ws / "config.json", cfg)

            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                rc = cv.main(["diff", str(ws)])
            self.assertEqual(rc, 1)
            self.assertIn("readback_quote", err.getvalue())
            self.assertFalse(stale_html.exists())

    def test_diff_format_only_vs_real_changes_and_no_em_dashes_in_page_labels(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _write_json(
                ws / "config.json",
                {"paper": "A4", "cv_language": "en", "chat_language": "es", "readback_quote": "Todo confirmado."},
            )
            (ws / "original.md").write_text(
                "Mateo Ríos\n"
                "mateo.rios@example.com | Bilbao, Spain\n"
                "Platform Lead / Vela Systems (2021 - 2024)\n"
                "- Deployed internal mesh across 4 clusters\n"
                "Maintained platform uptime of 99.9% across\n"
                "   regional clusters\n"
                "Automated backups for 8 services\n"
                "Latency delta -5%\n"
                "Skills: Python, Go\n"
                "B.S. Informatics, Universidad de Deusto\n",
                encoding="utf-8",
            )
            _write_json(
                ws / "facts.json",
                [
                    {"id": "F-01", "text": "Name is Mateo Ríos", "source": "cv", "status": "confirmed", "quote": "Mateo Ríos"},
                    {
                        "id": "F-02",
                        "text": "Contact: mateo.rios@example.com, Bilbao, Spain",
                        "source": "cv",
                        "status": "confirmed",
                        "quote": "mateo.rios@example.com | Bilbao, Spain",
                        "topics": ["contact"],
                    },
                    {
                        "id": "F-03",
                        "text": "Target: Principal Platform Engineer in Europe (English)",
                        "source": "user",
                        "status": "confirmed",
                        "quote": "Principal Platform Engineer en Europa en inglés",
                        "topics": ["target_role", "target_market"],
                    },
                    {
                        "id": "F-04",
                        "text": "Platform Lead at Vela Systems in Bilbao, Spain from 2021 to 2025",
                        "source": "user",
                        "status": "confirmed",
                        "quote": "Platform Lead en Vela Systems de 2021 a 2025",
                        "topics": ["role_identity"],
                        "role": "R-1",
                    },
                    {
                        "id": "F-05",
                        "text": "Deployed internal mesh across 4 clusters; maintained platform uptime of 99.9% across regional clusters; automated backups for 12 services; latency delta +5%",
                        "source": "user",
                        "status": "confirmed",
                        "quote": "4 clusters, 99,9% uptime, 12 servicios con backup y +5% delta",
                        "topics": ["role_results"],
                        "role": "R-1",
                    },
                    {
                        "id": "F-06",
                        "text": "Uses Python and Go",
                        "source": "cv",
                        "status": "confirmed",
                        "quote": "Skills: Python, Go",
                        "topics": ["current_tools"],
                    },
                    {
                        "id": "F-07",
                        "text": "B.S. Informatics, Universidad de Deusto",
                        "source": "cv",
                        "status": "confirmed",
                        "quote": "B.S. Informatics, Universidad de Deusto",
                        "topics": ["education"],
                    },
                ],
            )
            _write_json(
                ws / "gaps.json",
                [
                    {
                        "id": "G-01",
                        "topic": "employment_gaps",
                        "question": "Any employment gaps of 6+ months?",
                        "severity": "blocking",
                        "status": "answered",
                        "answer": "Ninguno.",
                        "fact_ids": [],
                    },
                    {
                        "id": "G-02",
                        "topic": "contradictions",
                        "question": "Was Vela Systems end year 2024 or 2025?",
                        "severity": "blocking",
                        "status": "answered",
                        "answer": "Hasta 2025.",
                        "fact_ids": ["F-04"],
                    },
                ],
            )
            _write_json(
                ws / "cv.json",
                {
                    "name": {"text": "Mateo Ríos", "fact_ids": ["F-01"]},
                    "contact": [
                        {"text": "mateo.rios@example.com", "fact_ids": ["F-02"]},
                        {"text": "Bilbao, Spain", "fact_ids": ["F-02"]},
                    ],
                    "headline": {"text": "Platform Lead", "fact_ids": ["F-04"]},
                    "summary": {"text": "Owned platform mesh across 4 clusters.", "fact_ids": ["F-05"]},
                    "experience": [
                        {
                            "role": "R-1",
                            "title": {"text": "Platform Lead", "fact_ids": ["F-04"]},
                            "employer": {"text": "Vela Systems", "fact_ids": ["F-04"]},
                            "dates": {"text": "2021 - 2025", "fact_ids": ["F-04"]},
                            "bullets": [
                                {"text": "Deployed internal mesh across 4 clusters", "fact_ids": ["F-05"]},
                                {"text": "Maintained platform uptime of 99.9% across regional clusters", "fact_ids": ["F-05"]},
                                {"text": "Automated backups for 12 services", "fact_ids": ["F-05"]},
                                {"text": "Latency delta +5%", "fact_ids": ["F-05"]},
                            ],
                        }
                    ],
                    "skills": [{"text": "Python, Go", "fact_ids": ["F-06"]}],
                    "education": [{"text": "B.S. Informatics, Universidad de Deusto", "fact_ids": ["F-07"]}],
                },
            )
            _write_json(
                ws / "changes.json",
                [
                    {"type": "kept", "section": "Header", "before": "Mateo Ríos", "after": "Mateo Ríos"},
                    {
                        "type": "changed",
                        "section": "ContactSep",
                        "before": "mateo.rios@example.com | Bilbao, Spain",
                        "after": "mateo.rios@example.com\nBilbao, Spain",
                        "reason": "Split contact items",
                        "fact_ids": ["F-02"],
                    },
                    {
                        "type": "added",
                        "section": "Summary",
                        "before": "",
                        "after": "Platform Lead\nOwned platform mesh across 4 clusters.",
                        "reason": "Added headline and summary",
                        "fact_ids": ["F-04", "F-05"],
                    },
                    {
                        "type": "changed",
                        "section": "DateChange",
                        "before": "Platform Lead / Vela Systems (2021 - 2024)",
                        "after": "Platform Lead\nVela Systems\n2021 - 2025",
                        "reason": "Updated end year to 2025",
                        "fact_ids": ["F-04"],
                    },
                    {
                        "type": "changed",
                        "section": "BulletOnly",
                        "before": "- Deployed internal mesh across 4 clusters",
                        "after": "Deployed internal mesh across 4 clusters",
                        "reason": "Removed markdown bullet",
                        "fact_ids": ["F-05"],
                    },
                    {
                        "type": "changed",
                        "section": "WrapOnly",
                        "before": "Maintained platform uptime of 99.9% across\n   regional clusters",
                        "after": "Maintained platform uptime of 99.9% across regional clusters",
                        "reason": "Unwrapped line break",
                        "fact_ids": ["F-05"],
                    },
                    {
                        "type": "changed",
                        "section": "NumberChange",
                        "before": "Automated backups for 8 services",
                        "after": "Automated backups for 12 services",
                        "reason": "Corrected service count",
                        "fact_ids": ["F-05"],
                    },
                    {
                        "type": "changed",
                        "section": "SignChange",
                        "before": "Latency delta -5%",
                        "after": "Latency delta +5%",
                        "reason": "Corrected sign",
                        "fact_ids": ["F-05"],
                    },
                    {
                        "type": "changed",
                        "section": "HeadingInline",
                        "before": "Skills: Python, Go",
                        "after": "Python, Go",
                        "reason": "Removed inline section label",
                        "fact_ids": ["F-06"],
                    },
                    {
                        "type": "kept",
                        "section": "Education",
                        "before": "B.S. Informatics, Universidad de Deusto",
                        "after": "B.S. Informatics, Universidad de Deusto",
                    },
                ],
            )

            self.assertEqual(cv.diff(ws), [])
            doc_es = (ws / "mateo_rios_cv_changes.html").read_text(encoding="utf-8")
            # Zero em dashes anywhere in the page's own labels (CV content also has none).
            self.assertNotIn("\u2014", doc_es)
            # 4 changed (DateChange, NumberChange, SignChange, HeadingInline), 3 format only (ContactSep, BulletOnly, WrapOnly),
            # 1 added, 0 removed, 2 kept.
            self.assertIn('<div class="stat"><b>4</b><span>Modificado</span></div>', doc_es)
            self.assertIn('<div class="stat"><b>3</b><span>Solo formato</span></div>', doc_es)
            self.assertIn('<div class="stat"><b>1</b><span>Añadido</span></div>', doc_es)
            self.assertIn('<div class="stat"><b>0</b><span>Eliminado</span></div>', doc_es)
            self.assertIn('<div class="stat"><b>2</b><span>Sin cambios</span></div>', doc_es)

            for fmt_sec in ("ContactSep", "BulletOnly", "WrapOnly"):
                card = doc_es.split(f"<h2>{fmt_sec}</h2>", 1)[1].split("</section>", 1)[0]
                self.assertIn('<span class="badge">Solo formato</span>', card)
                self.assertNotIn("<del>", card)
                self.assertNotIn("<ins>", card)

            for chg_sec, del_tok, ins_tok in (
                ("DateChange", "<del>2024</del>", "<ins>2025</ins>"),
                ("NumberChange", "<del>8</del>", "<ins>12</ins>"),
                ("SignChange", "<del>-5%</del>", "<ins>+5%</ins>"),
                ("HeadingInline", "<del>Skills</del>", ""),
            ):
                card = doc_es.split(f"<h2>{chg_sec}</h2>", 1)[1].split("</section>", 1)[0]
                self.assertIn('<span class="badge">Modificado</span>', card)
                self.assertIn(del_tok, card)
                if ins_tok:
                    self.assertIn(ins_tok, card)

            # Verify English 'Format only' label and absence of em dashes in English too.
            cfg = json.loads((ws / "config.json").read_text(encoding="utf-8"))
            cfg["chat_language"] = "en"
            _write_json(ws / "config.json", cfg)
            self.assertEqual(cv.diff(ws), [])
            doc_en = (ws / "mateo_rios_cv_changes.html").read_text(encoding="utf-8")
            self.assertNotIn("\u2014", doc_en)
            self.assertIn('<div class="stat"><b>4</b><span>Changed</span></div>', doc_en)
            self.assertIn('<div class="stat"><b>3</b><span>Format only</span></div>', doc_en)

    def test_diff_word_tokenization_splits_punctuation_and_keeps_special_tokens_whole(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            cfg = json.loads((ws / "config.json").read_text(encoding="utf-8"))
            cfg["chat_language"] = "en"
            _write_json(ws / "config.json", cfg)

            orig_extra = (
                "Built engines in TypeScript, C++, C#, Node.js, cutting 50%, at elena.morales@example.com, https://example.com/elena/v1,\n"
                "Rewrote legacy C++ daemon in Rust and tuned C# worker from 40% to 50% (ops@example.com, https://example.com/elena/v1)\n"
            )
            (ws / "original.md").write_text(
                (ws / "original.md").read_text(encoding="utf-8") + orig_extra,
                encoding="utf-8",
            )
            facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))
            facts.extend(
                [
                    {
                        "id": "F-301",
                        "text": "Built core engines in TypeScript, C++, C#, Node.js cutting 50% at elena.morales@example.com and https://example.com/elena/v1",
                        "source": "cv",
                        "status": "confirmed",
                        "quote": "Built engines in TypeScript, C++, C#, Node.js, cutting 50%, at elena.morales@example.com, https://example.com/elena/v1,",
                        "role": "R-1",
                    },
                    {
                        "id": "F-302",
                        "text": "Rewrote legacy C daemon in Go and tuned Node.js worker from 40% to 60% (platform@example.org, https://example.com/elena/v2)",
                        "source": "user",
                        "status": "confirmed",
                        "quote": "pasamos de C++ a C y Go, de C# a Node.js, de 40% a 60%, platform@example.org y https://example.com/elena/v2",
                        "role": "R-1",
                    },
                ]
            )
            _write_json(ws / "facts.json", facts)

            cv_data = _make_passing_cv(ws)
            after_punct = "Built core engines in TypeScript · C++ · C# · Node.js cutting 50% at elena.morales@example.com and https://example.com/elena/v1"
            after_whole = "Rewrote legacy C daemon in Go and tuned Node.js worker from 40% to 60% (platform@example.org, https://example.com/elena/v2)"
            cv_data["experience"][0]["bullets"].extend(
                [
                    {"text": after_punct, "fact_ids": ["F-301"]},
                    {"text": after_whole, "fact_ids": ["F-302"]},
                ]
            )
            _write_json(ws / "cv.json", cv_data)

            changes = _make_passing_changes(ws)
            changes.extend(
                [
                    {
                        "type": "changed",
                        "section": "PunctSplit",
                        "before": "Built engines in TypeScript, C++, C#, Node.js, cutting 50%, at elena.morales@example.com, https://example.com/elena/v1,",
                        "after": after_punct,
                        "reason": "Added core qualifier and cleaned punctuation",
                        "fact_ids": ["F-301"],
                    },
                    {
                        "type": "changed",
                        "section": "WholeTokens",
                        "before": "Rewrote legacy C++ daemon in Rust and tuned C# worker from 40% to 50% (ops@example.com, https://example.com/elena/v1)",
                        "after": after_whole,
                        "reason": "Updated languages, percentage, email and URL",
                        "fact_ids": ["F-302"],
                    },
                ]
            )
            _write_json(ws / "changes.json", changes)

            self.assertEqual(cv.diff(ws), [])
            doc = (ws / "elena_morales_cv_changes.html").read_text(encoding="utf-8")

            punct_card = doc.split("<h2>PunctSplit</h2>", 1)[1].split("</section>", 1)[0]
            # Only added words 'core' and 'and' are highlighted; unchanged tokens next to removed commas are unmarked.
            self.assertNotIn("<del>", punct_card)
            self.assertIn("<ins>core</ins>", punct_card)
            self.assertIn("<ins>and</ins>", punct_card)
            for token in ("TypeScript", "C++", "C#", "Node.js", "50%", "elena.morales@example.com", "https://example.com/elena/v1"):
                self.assertNotIn(f"<ins>{token}", punct_card)
                self.assertNotIn(f"<del>{token}", punct_card)

            whole_card = doc.split("<h2>WholeTokens</h2>", 1)[1].split("</section>", 1)[0]
            # C++ -> C marks whole <del>C++</del> (never C<del>++</del>); C#, Node.js, 50%, emails and URLs also stay whole.
            self.assertIn("<del>C++</del>", whole_card)
            self.assertIn("<ins>C</ins>", whole_card)
            self.assertNotIn("<del>++</del>", whole_card)
            self.assertIn("<del>C#</del>", whole_card)
            self.assertIn("<ins>Node.js</ins>", whole_card)
            self.assertIn("<del>50%</del>", whole_card)
            self.assertIn("<ins>60%</ins>", whole_card)
            self.assertIn("<del>ops@example.com</del>", whole_card)
            self.assertIn("<ins>platform@example.org</ins>", whole_card)
            self.assertIn("<del>https://example.com/elena/v1</del>", whole_card)
            self.assertIn("<ins>https://example.com/elena/v2</ins>", whole_card)

    def test_diff_user_quote_shows_gap_question_or_fact_text_never_bare_ok(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))
            facts.extend(
                [
                    {
                        "id": "F-401",
                        "text": "Led on-call rotation across 3 European zones",
                        "source": "user",
                        "status": "confirmed",
                        "quote": "ok",
                        "role": "R-1",
                    },
                    {
                        "id": "F-402",
                        "text": "Maintained 15 Terraform modules",
                        "source": "user",
                        "status": "confirmed",
                        "quote": "ok",
                        "role": "R-1",
                    },
                    {
                        "id": "F-403",
                        "text": "Archived 6 legacy clusters",
                        "source": "file",
                        "file": "notes.txt",
                        "status": "confirmed",
                        "quote": "6 legacy clusters archived",
                        "role": "R-1",
                    },
                ]
            )
            _write_json(ws / "facts.json", facts)

            gaps = json.loads((ws / "gaps.json").read_text(encoding="utf-8"))
            gaps.append(
                {
                    "id": "G-401",
                    "topic": "role_results",
                    "role": "R-1",
                    "question": "Did you lead the on-call rotation across 3 European zones?",
                    "severity": "blocking",
                    "status": "answered",
                    "answer": "ok",
                    "fact_ids": ["F-401"],
                }
            )
            _write_json(ws / "gaps.json", gaps)

            cv_data = _make_passing_cv(ws)
            cv_data["experience"][0]["bullets"].extend(
                [
                    {"text": "Led on-call rotation across 3 European zones.", "fact_ids": ["F-401"]},
                    {"text": "Maintained 15 Terraform modules.", "fact_ids": ["F-402"]},
                    {"text": "Archived 6 legacy clusters.", "fact_ids": ["F-403"]},
                ]
            )
            _write_json(ws / "cv.json", cv_data)

            changes = _make_passing_changes(ws)
            changes.extend(
                [
                    {
                        "type": "added",
                        "section": "GapAnsweredOk",
                        "before": "",
                        "after": "Led on-call rotation across 3 European zones.",
                        "reason": "Confirmed in interview",
                        "fact_ids": ["F-401"],
                    },
                    {
                        "type": "added",
                        "section": "FactFallbackOk",
                        "before": "",
                        "after": "Maintained 15 Terraform modules.",
                        "reason": "Confirmed directly",
                        "fact_ids": ["F-402"],
                    },
                    {
                        "type": "added",
                        "section": "FileKeptAsIs",
                        "before": "",
                        "after": "Archived 6 legacy clusters.",
                        "reason": "From notes",
                        "fact_ids": ["F-403"],
                    },
                ]
            )
            _write_json(ws / "changes.json", changes)

            self.assertEqual(cv.diff(ws), [])
            doc = (ws / "elena_morales_cv_changes.html").read_text(encoding="utf-8")
            self.assertNotIn("<blockquote>“ok”</blockquote>", doc)

            gap_card = doc.split("<h2>GapAnsweredOk</h2>", 1)[1].split("</section>", 1)[0]
            self.assertIn("<b>Did you lead the on-call rotation across 3 European zones?</b> “ok”", gap_card)

            fallback_card = doc.split("<h2>FactFallbackOk</h2>", 1)[1].split("</section>", 1)[0]
            self.assertIn("<b>Maintained 15 Terraform modules:</b> “ok”", fallback_card)

            file_card = doc.split("<h2>FileKeptAsIs</h2>", 1)[1].split("</section>", 1)[0]
            self.assertIn("De tus archivos", file_card)
            self.assertIn("<b>notes.txt:</b> “6 legacy clusters archived”", file_card)

    def test_diff_section_headings_kept_across_languages_and_excluded_from_counts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            cfg = json.loads((ws / "config.json").read_text(encoding="utf-8"))
            cfg["cv_language"] = "es"
            cfg["chat_language"] = "en"
            _write_json(ws / "config.json", cfg)

            orig = (ws / "original.md").read_text(encoding="utf-8")
            (ws / "original.md").write_text(
                "Experience\n"
                + orig
                + "Educación\n"
                + "Certifications\n"
                + "Expired Cloud Badge\n",
                encoding="utf-8",
            )
            _make_passing_cv(ws)

            # A dropped section's heading ('Certifications', absent from cv.json) cannot be 'kept'.
            bad_changes = _make_passing_changes(ws) + [
                {"type": "kept", "section": "Experience", "before": "Experience", "after": "EXPERIENCIA"},
                {"type": "kept", "section": "Education", "before": "Educación", "after": "EDUCACIÓN"},
                {"type": "kept", "section": "Certifications", "before": "Certifications", "after": "Certifications"},
                {"type": "removed", "section": "Certifications", "before": "Expired Cloud Badge", "after": "", "reason": "Expired"},
            ]
            _write_json(ws / "changes.json", bad_changes)
            probs = cv.diff(ws)
            self.assertTrue(any("Certifications" in p and "cv.json" in p for p in probs), probs)

            # Marking active headings 'kept' (matching rendered names in either language) and dropped heading 'removed'
            # passes validation and excludes all three headings from Kept and Removed counts.
            good_changes = _make_passing_changes(ws) + [
                {"type": "kept", "section": "Experience", "before": "Experience", "after": "EXPERIENCIA"},
                {"type": "kept", "section": "Education", "before": "Educación", "after": "EDUCATION"},
                {"type": "removed", "section": "Certifications", "before": "Certifications", "after": "", "reason": "Section dropped"},
                {"type": "removed", "section": "Certifications", "before": "Expired Cloud Badge", "after": "", "reason": "Expired"},
            ]
            _write_json(ws / "changes.json", good_changes)
            self.assertEqual(cv.diff(ws), [])
            doc = (ws / "elena_morales_cv_changes.html").read_text(encoding="utf-8")
            # Only the 1 real education item is counted in Kept; only 'Expired Cloud Badge' (1) is counted in Removed.
            self.assertIn('<div class="stat"><b>1</b><span>Kept</span></div>', doc)
            self.assertIn('<div class="stat"><b>1</b><span>Removed</span></div>', doc)


class CareerBreakAboutPublicationsAndGatePolishTests(unittest.TestCase):
    def test_career_break_validation_one_page_pdf_and_diff(self) -> None:
        import pypdf

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))
            facts.extend(
                [
                    {
                        "id": "F-200",
                        "text": "Career break for family caregiving from 2020 to 2021",
                        "source": "user",
                        "status": "confirmed",
                        "quote": "parón laboral por cuidado familiar de 2020 a 2021",
                    },
                    {
                        "id": "F-201",
                        "text": "Worked as Platform Engineer at IberCloud from 2018 to 2020",
                        "source": "user",
                        "status": "confirmed",
                        "quote": "Platform Engineer en IberCloud de 2018 a 2020",
                        "topics": ["role_identity"],
                        "role": "R-0",
                    },
                    {
                        "id": "F-202",
                        "text": "Automated Kubernetes provisioning for 6 clusters at IberCloud",
                        "source": "user",
                        "status": "confirmed",
                        "quote": "automaticé 6 clústeres de Kubernetes en IberCloud",
                        "topics": ["role_results"],
                        "role": "R-0",
                    },
                ]
            )
            _write_json(ws / "facts.json", facts)

            # Reject disallowed keys, missing dates, and item rule violations on a career break.
            for bad_break, token in (
                ({"break": {"text": "Career break — family caregiving", "fact_ids": ["F-200"]}}, "dates"),
                (
                    {
                        "break": {"text": "Career break — family caregiving", "fact_ids": ["F-200"]},
                        "dates": {"text": "2020 – 2021", "fact_ids": ["F-200"]},
                        "role": "R-BRK",
                    },
                    "role",
                ),
                (
                    {
                        "break": {"text": "Career break — family caregiving", "fact_ids": ["F-200"]},
                        "dates": {"text": "2020 – 2021", "fact_ids": ["F-200"]},
                        "employer": {"text": "Northwind Labs", "fact_ids": ["F-004"]},
                    },
                    "employer",
                ),
                (
                    {
                        "break": {"text": "Career break — family caregiving", "fact_ids": ["F-200"]},
                        "dates": {"text": "2020 – 2021", "fact_ids": ["F-200"]},
                        "bullets": [{"text": "Cut latency 30%.", "fact_ids": ["F-005"]}],
                    },
                    "bullets",
                ),
                (
                    {
                        "break": {"text": "Career break for 9 months", "fact_ids": ["F-200"]},
                        "dates": {"text": "2020 – 2021", "fact_ids": ["F-200"]},
                    },
                    "9",
                ),
            ):
                cv_bad = _make_passing_cv(ws)
                cv_bad["experience"].append(bad_break)
                _write_json(ws / "cv.json", cv_bad)
                probs = cv.check(ws)
                self.assertTrue(any(token in p for p in probs), (token, probs))
                self.assertFalse(any("R-BRK" in p and "coverage" in p for p in probs), probs)

            # Valid career break between R-1 and R-0 renders on one line with its dates in order, 1-page PDF.
            cv_data = _make_passing_cv(ws)
            cv_data["experience"].extend(
                [
                    {
                        "break": {"text": "Career break — family caregiving", "fact_ids": ["F-200"]},
                        "dates": {"text": "2020 – 2021", "fact_ids": ["F-200"]},
                    },
                    {
                        "role": "R-0",
                        "title": {"text": "Platform Engineer", "fact_ids": ["F-201"]},
                        "employer": {"text": "IberCloud", "fact_ids": ["F-201"]},
                        "dates": {"text": "2018 – 2020", "fact_ids": ["F-201"]},
                        "bullets": [
                            {"text": "Automated Kubernetes provisioning for 6 clusters.", "fact_ids": ["F-202"]}
                        ],
                    },
                ]
            )
            _write_json(ws / "cv.json", cv_data)
            self.assertEqual(cv.check(ws), [])
            self.assertEqual(cv.render(ws), [])

            reader = pypdf.PdfReader(str(ws / "elena_morales_cv.pdf"))
            self.assertEqual(len(reader.pages), 1)
            spans: list[tuple[float, str]] = []
            reader.pages[0].extract_text(
                visitor_text=lambda text, cm, tm, _font, _sz: spans.append((round(float(cm[5]) + float(tm[5]), 2), " ".join(text.split())))
                if text and text.strip()
                else None
            )
            r1_y = next(y for y, t in spans if "Northwind Labs" in t)
            brk_y = next(y for y, t in spans if "Career break — family caregiving" in t)
            brk_dates_y = next(y for y, t in spans if t == "2020 – 2021")
            r0_y = next(y for y, t in spans if "IberCloud" in t)
            self.assertEqual(brk_y, brk_dates_y)
            self.assertGreater(r1_y, brk_y)
            self.assertGreater(brk_y, r0_y)

            # Break items must be covered in changes.json for diff to pass.
            changes = _make_passing_changes(ws)
            changes.append(
                {
                    "type": "added",
                    "section": "Experience",
                    "before": "",
                    "after": "Platform Engineer\nIberCloud\n2018 – 2020\nAutomated Kubernetes provisioning for 6 clusters.",
                    "reason": "Added earlier IberCloud role",
                    "fact_ids": ["F-201", "F-202"],
                }
            )
            _write_json(ws / "changes.json", changes)
            diff_probs = cv.diff(ws)
            self.assertTrue(any("Career break — family caregiving" in p for p in diff_probs), diff_probs)
            self.assertTrue(any("2020 – 2021" in p for p in diff_probs), diff_probs)

            changes.append(
                {
                    "type": "added",
                    "section": "Experience",
                    "before": "",
                    "after": "Career break — family caregiving\n2020 – 2021",
                    "reason": "Documented confirmed caregiving career break on timeline",
                    "fact_ids": ["F-200"],
                }
            )
            _write_json(ws / "changes.json", changes)
            self.assertEqual(cv.diff(ws), [])
            diff_doc = (ws / "elena_morales_cv_changes.html").read_text(encoding="utf-8")
            self.assertIn("Career break — family caregiving", diff_doc)
            self.assertIn("2020 – 2021", diff_doc)

    def test_employer_about_renders_one_line_under_role_header_before_bullets(self) -> None:
        import pypdf

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))
            facts.append(
                {
                    "id": "F-210",
                    "text": "Northwind Labs is a European cloud analytics SaaS; hired to unify multi-region infrastructure",
                    "source": "user",
                    "status": "confirmed",
                    "quote": "SaaS europeo de analítica cloud; me contrataron para unificar infraestructura multirregión",
                    "role": "R-1",
                }
            )
            _write_json(ws / "facts.json", facts)

            # Invalid number in 'about' is rejected by normal item rules.
            cv_bad = _make_passing_cv(ws)
            cv_bad["experience"][0]["about"] = {
                "text": "Cloud SaaS serving 99 countries; hired to unify multi-region infra.",
                "fact_ids": ["F-210"],
            }
            _write_json(ws / "cv.json", cv_bad)
            self.assertTrue(any("about" in p and "99" in p for p in cv.check(ws)))

            about_line = "European cloud analytics SaaS; hired to unify multi-region infrastructure."
            cv_data = _make_passing_cv(ws)
            cv_data["experience"][0]["about"] = {"text": about_line, "fact_ids": ["F-210"]}
            _write_json(ws / "cv.json", cv_data)
            self.assertEqual(cv.render(ws), [])

            reader = pypdf.PdfReader(str(ws / "elena_morales_cv.pdf"))
            self.assertEqual(len(reader.pages), 1)
            spans: list[tuple[float, str]] = []
            reader.pages[0].extract_text(
                visitor_text=lambda text, cm, tm, _font, _sz: spans.append((round(float(cm[5]) + float(tm[5]), 2), " ".join(text.split())))
                if text and text.strip()
                else None
            )
            hdr_y = next(y for y, t in spans if "senior platform engineer, Northwind Labs" in t)
            about_ys = [y for y, t in spans if t == about_line]
            bullet_y = next(y for y, t in spans if "Oversaw 1.200.000 USD cloud budget" in t)
            self.assertEqual(len(about_ys), 1)
            self.assertGreater(hdr_y, about_ys[0])
            self.assertGreater(about_ys[0], bullet_y)
            between_ys = {y for y, _ in spans if bullet_y < y < hdr_y}
            self.assertEqual(between_ys, {about_ys[0]})

            changes = _make_passing_changes(ws)
            self.assertTrue(any(about_line in p for p in cv.diff(ws)))
            changes.append(
                {
                    "type": "added",
                    "section": "Experience",
                    "before": "",
                    "after": about_line,
                    "reason": "Added employer context and hiring mandate",
                    "fact_ids": ["F-210"],
                }
            )
            _write_json(ws / "changes.json", changes)
            self.assertEqual(cv.diff(ws), [])

    def test_multiple_unconfirmed_facts_summarized_after_gaps_and_quote_warnings_deduped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            base_facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))

            # 3 unconfirmed facts -> one summary line without ellipsis, placed after gap lines.
            facts_3 = list(base_facts) + [
                {
                    "id": f"F-30{i}",
                    "text": f"Pending claim {i}",
                    "source": "user",
                    "status": "unconfirmed",
                    "quote": f"pendiente {i}",
                }
                for i in range(1, 4)
            ]
            _write_json(ws / "facts.json", facts_3)
            gaps = json.loads((ws / "gaps.json").read_text(encoding="utf-8"))
            gaps[0]["status"] = "open"
            gaps[0]["answer"] = ""
            _write_json(ws / "gaps.json", gaps)

            probs_3 = cv.check(ws)
            unconf_3 = [p for p in probs_3 if "unconfirmed" in p]
            self.assertEqual(len(unconf_3), 1, probs_3)
            self.assertIn("3 facts are still unconfirmed (F-301, F-302, F-303)", unconf_3[0])

            # 42 unconfirmed facts + open gap + uncovered topic -> single summary line with '...' after all gap lines.
            facts_42 = [dict(f) for f in base_facts]
            for f in facts_42:
                if f.get("topics") == ["current_tools"]:
                    f["topics"] = []
            facts_42.extend(
                {
                    "id": f"F-{400 + i:03d}",
                    "text": f"Pending claim {i}",
                    "source": "user",
                    "status": "unconfirmed",
                    "quote": f"pendiente {i}",
                }
                for i in range(1, 43)
            )
            _write_json(ws / "facts.json", facts_42)
            probs_42 = cv.check(ws)
            unconf_42 = [p for p in probs_42 if "unconfirmed" in p]
            self.assertEqual(len(unconf_42), 1, probs_42)
            self.assertIn("42 facts are still unconfirmed (F-401, F-402, F-403, ...)", unconf_42[0])
            gap_indices = [i for i, p in enumerate(probs_42) if p.startswith("G-") or p.startswith("gaps.json")]
            self.assertTrue(gap_indices, probs_42)
            self.assertGreater(probs_42.index(unconf_42[0]), max(gap_indices), probs_42)

        # Quote-number warning printed once per run even with ambiguous repeats and duplicate fact ids.
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))
            dup_fact = {
                "id": "F-077",
                "text": "Scaled 1,000 services (1000 total) across 8 teams and 8 squads",
                "source": "user",
                "status": "confirmed",
                "quote": "escalé mil servicios en ocho equipos",
            }
            facts.extend([dup_fact, dict(dup_fact)])
            _write_json(ws / "facts.json", facts)
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                cv.check(ws)
            warn_lines = [ln for ln in err.getvalue().splitlines() if ln.startswith("warning:")]
            self.assertEqual(len(warn_lines), 2, warn_lines)
            self.assertEqual(len(set(warn_lines)), 2, warn_lines)

    def test_failed_render_and_diff_remove_only_marked_outputs_and_preserve_user_files(self) -> None:
        import pypdf
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import Paragraph as RLParagraph, SimpleDocTemplate as RLDoc

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            _make_passing_cv(ws)
            _make_passing_changes(ws)
            self.assertEqual(cv.render(ws), [])
            self.assertEqual(cv.diff(ws), [])

            own_pdf = ws / "elena_morales_cv.pdf"
            own_html = ws / "elena_morales_cv_changes.html"
            self.assertEqual(pypdf.PdfReader(str(own_pdf)).metadata.creator, "cv-polish")
            self.assertIn('<meta name="generator" content="cv-polish">', own_html.read_text(encoding="utf-8"))

            # Create a real user PDF named x_cv.pdf without the cv-polish Creator marker, plus a stub PDF and user HTML.
            buf = io.BytesIO()
            RLDoc(buf).build([RLParagraph("User original CV", getSampleStyleSheet()["Normal"])])
            user_pdf_bytes = buf.getvalue()
            x_pdf = ws / "x_cv.pdf"
            x_pdf.write_bytes(user_pdf_bytes)
            stub_pdf = ws / "draft_cv.pdf"
            stub_pdf.write_bytes(b"%PDF-1.4 user draft\n")
            x_html = ws / "x_cv_changes.html"
            x_html.write_text("<!DOCTYPE html><html><head><title>User notes</title></head><body>Hi</body></html>\n", encoding="utf-8")
            other_file = ws / "notes.txt"
            other_file.write_text("keep me\n", encoding="utf-8")

            # Change name in cv.json and break validation -> old elena_morales_cv.pdf is removed, user files & own_html survive.
            cv_data = json.loads((ws / "cv.json").read_text(encoding="utf-8"))
            cv_data["name"] = {"text": "Ana Ruiz", "fact_ids": ["F-001"]}
            _write_json(ws / "cv.json", cv_data)

            err_r = io.StringIO()
            with contextlib.redirect_stderr(err_r):
                self.assertEqual(cv.main(["render", str(ws)]), 1)
            self.assertNotIn("EOF marker", err_r.getvalue())
            self.assertFalse(own_pdf.exists())
            self.assertEqual(x_pdf.read_bytes(), user_pdf_bytes)
            self.assertTrue(stub_pdf.is_file())
            self.assertTrue(own_html.is_file())
            self.assertTrue(x_html.is_file())
            self.assertTrue(other_file.is_file())

            # Failed diff when cv.json is malformed removes own_html, while user's x_cv_changes.html and x_cv.pdf survive.
            _make_passing_cv(ws)
            self.assertEqual(cv.render(ws), [])
            # Now replace elena_morales_cv.pdf with user's own PDF (same slug filename!) while keeping an older cv-polish PDF.
            older_own_pdf = ws / "previous_name_cv.pdf"
            older_own_pdf.write_bytes((ws / "elena_morales_cv.pdf").read_bytes())
            (ws / "elena_morales_cv.pdf").write_bytes(user_pdf_bytes)
            (ws / "cv.json").write_text("{malformed json\n", encoding="utf-8")

            self.assertTrue(cv.render(ws))
            self.assertFalse(older_own_pdf.exists())
            self.assertEqual((ws / "elena_morales_cv.pdf").read_bytes(), user_pdf_bytes)

            self.assertTrue(cv.diff(ws))
            self.assertFalse(own_html.exists())
            self.assertTrue(x_html.is_file())
            self.assertEqual(x_pdf.read_bytes(), user_pdf_bytes)
            self.assertTrue(other_file.is_file())

    def test_gap_topic_with_entry_problem_not_reported_again_as_uncovered(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))
            for f in facts:
                f.pop("topics", None)
            facts.append(
                {
                    "id": "F-250",
                    "text": "Earlier role at Halcyon Systems",
                    "source": "user",
                    "status": "confirmed",
                    "quote": "trabajé en Halcyon Systems",
                    "role": "R-3",
                }
            )
            _write_json(ws / "facts.json", facts)
            _write_json(
                ws / "gaps.json",
                [
                    {
                        "id": "G-001",
                        "topic": "employment_gaps",
                        "question": "Any employment gaps?",
                        "severity": "blocking",
                        "status": "open",
                        "answer": "",
                        "fact_ids": [],
                    },
                    {
                        "id": "G-002",
                        "topic": "contradictions",
                        "question": "Confirm timeline?",
                        "severity": "blocking",
                        "status": "declined",
                        "answer": "Prefiero no responder.",
                        "fact_ids": [],
                    },
                    {
                        "id": "G-003",
                        "topic": "target_role",
                        "question": "Target role?",
                        "severity": "blocking",
                        "status": "open",
                        "answer": "",
                        "fact_ids": [],
                    },
                    {
                        "id": "G-004",
                        "topic": "contact",
                        "question": "Contact details?",
                        "severity": "blocking",
                        "status": "declined",
                        "answer": "No doy contacto.",
                        "fact_ids": [],
                    },
                    {
                        "id": "G-005",
                        "topic": "role_identity",
                        "role": "R-1",
                        "question": "Confirm R-1 title and dates?",
                        "severity": "blocking",
                        "status": "declined",
                        "answer": "No respondo.",
                        "fact_ids": [],
                    },
                    {
                        "id": "G-006",
                        "topic": "role_results",
                        "role": "R-1",
                        "question": "R-1 results?",
                        "severity": "blocking",
                        "status": "open",
                        "answer": "",
                        "fact_ids": [],
                    },
                ],
            )
            problems = cv.check(ws)
            for gid in ("G-001", "G-002", "G-003", "G-004", "G-005", "G-006"):
                self.assertTrue(any(p.startswith(f"{gid}:") for p in problems), (gid, problems))
            for already_reported in (
                "gaps.json (employment_gaps):",
                "gaps.json (contradictions):",
                "gaps.json (target_role):",
                "gaps.json (contact):",
                "gaps.json (role_identity / R-1):",
                "gaps.json (role_results / R-1):",
            ):
                self.assertFalse(any(p.startswith(already_reported) for p in problems), (already_reported, problems))
            # Topics and roles with no gap entry at all are still reported as uncovered.
            for still_uncovered in (
                "gaps.json (target_market):",
                "gaps.json (education):",
                "gaps.json (current_tools):",
                "gaps.json (role_identity / R-3):",
                "gaps.json (role_results / R-3):",
            ):
                self.assertTrue(any(p.startswith(still_uncovered) for p in problems), (still_uncovered, problems))

    def test_publications_validation_and_rendering_after_certifications(self) -> None:
        import pypdf

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))
            facts.extend(
                [
                    {
                        "id": "F-260",
                        "text": "Certified Kubernetes Administrator (CKA)",
                        "source": "user",
                        "status": "confirmed",
                        "quote": "Certified Kubernetes Administrator (CKA)",
                    },
                    {
                        "id": "F-261",
                        "text": "Published 'Zero-Downtime Control Planes' in USENIX ;login:, 2024",
                        "source": "user",
                        "status": "confirmed",
                        "quote": "publiqué Zero-Downtime Control Planes en USENIX ;login: en 2024",
                    },
                    {
                        "id": "F-262",
                        "text": "Spanish (Native) and English (Fluent)",
                        "source": "user",
                        "status": "confirmed",
                        "quote": "español nativo e inglés fluido",
                    },
                ]
            )
            _write_json(ws / "facts.json", facts)

            # Unverified number in publications fails item validation.
            cv_bad = _make_passing_cv(ws)
            cv_bad["publications"] = [
                {"text": "'Zero-Downtime Control Planes', USENIX ;login:, 2023", "fact_ids": ["F-261"]}
            ]
            _write_json(ws / "cv.json", cv_bad)
            self.assertTrue(any("publications[0]" in p and "2023" in p for p in cv.check(ws)))

            pub_text = "'Zero-Downtime Control Planes', USENIX ;login:, 2024"
            cv_data = _make_passing_cv(ws)
            cv_data["certifications"] = [
                {"text": "Certified Kubernetes Administrator (CKA)", "fact_ids": ["F-260"]}
            ]
            cv_data["publications"] = [{"text": pub_text, "fact_ids": ["F-261"]}]
            cv_data["languages"] = [{"text": "Spanish (Native), English (Fluent)", "fact_ids": ["F-262"]}]
            _write_json(ws / "cv.json", cv_data)

            for lang, cert_h, pub_h, lang_h in (
                ("en", "CERTIFICATIONS", "PUBLICATIONS", "LANGUAGES"),
                ("es", "CERTIFICACIONES", "PUBLICACIONES", "IDIOMAS"),
            ):
                cfg = json.loads((ws / "config.json").read_text(encoding="utf-8"))
                cfg["cv_language"] = lang
                _write_json(ws / "config.json", cfg)
                self.assertEqual(cv.render(ws), [])
                norm = " ".join((pypdf.PdfReader(str(ws / "elena_morales_cv.pdf")).pages[0].extract_text() or "").split())
                cursor = 0
                for token in (cert_h, "Certified Kubernetes Administrator (CKA)", pub_h, pub_text, lang_h):
                    idx = norm.find(token, cursor)
                    self.assertNotEqual(idx, -1, (lang, token, norm))
                    cursor = idx + len(token)


class FileSourceAndFrenchCvTests(unittest.TestCase):
    def test_file_source_validation_and_unconfirmed_rule(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))
            facts.extend(
                [
                    {
                        "id": "F-500",
                        "text": "Migrated 40 microservices at Northwind Labs",
                        "source": "file",
                        "file": "linkedin_export.csv",
                        "entry": "pos-1",
                        "status": "confirmed",
                        "quote": "Led migration of 40 microservices across EU regions",
                        "role": "R-1",
                    },
                    {
                        "id": "F-501",
                        "text": "Speaks French natively",
                        "source": "file",
                        "file": "cv_2022.pdf",
                        "status": "confirmed",
                        "quote": "Languages: Spanish, English, French",
                    },
                ]
            )
            _write_json(ws / "facts.json", facts)
            self.assertEqual(cv.check(ws), [])

            # Unconfirmed file fact fails gate like any other fact.
            facts[0]["status"] = "confirmed"
            facts[-1]["status"] = "unconfirmed"
            _write_json(ws / "facts.json", facts)
            self.assertTrue(any("F-501" in p and "unconfirmed" in p for p in cv.check(ws)))

            # Missing 'file', empty 'entry', and 'file'/'entry' on 'cv'/'user' sources all fail.
            facts[-1]["status"] = "confirmed"
            facts.extend(
                [
                    {
                        "id": "F-502",
                        "text": "Missing file name",
                        "source": "file",
                        "status": "confirmed",
                        "quote": "Some quote in another file",
                    },
                    {
                        "id": "F-503",
                        "text": "Empty entry id",
                        "source": "file",
                        "file": "ledger.md",
                        "entry": "  ",
                        "status": "confirmed",
                        "quote": "Some quote in ledger",
                    },
                    {
                        "id": "F-504",
                        "text": "Full name is Elena Morales",
                        "source": "cv",
                        "file": "cv_2022.pdf",
                        "status": "confirmed",
                        "quote": "Elena Morales",
                    },
                    {
                        "id": "F-505",
                        "text": "Spoke at KubeCon",
                        "source": "user",
                        "entry": "talk-1",
                        "status": "confirmed",
                        "quote": "di una charla en KubeCon",
                    },
                ]
            )
            _write_json(ws / "facts.json", facts)
            probs = cv.check(ws)
            self.assertTrue(any("F-502" in p and "'file'" in p for p in probs), probs)
            self.assertTrue(any("F-503" in p and "'entry'" in p for p in probs), probs)
            self.assertTrue(any("F-504" in p and "'file'" in p for p in probs), probs)
            self.assertTrue(any("F-505" in p and "'entry'" in p for p in probs), probs)

    def test_diff_labels_file_source_separately_from_user_answers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))
            facts.append(
                {
                    "id": "F-510",
                    "text": "Migrated 40 microservices across EU regions",
                    "source": "file",
                    "file": "linkedin_<script>x()</script>.csv",
                    "entry": "row-4",
                    "status": "confirmed",
                    "quote": "Migrated 40 services <script>q()</script>",
                    "role": "R-1",
                }
            )
            _write_json(ws / "facts.json", facts)

            cv_data = _make_passing_cv(ws)
            cv_data["experience"][0]["bullets"].append(
                {"text": "Migrated 40 microservices across EU regions.", "fact_ids": ["F-510"]}
            )
            _write_json(ws / "cv.json", cv_data)

            changes = _make_passing_changes(ws)
            changes.append(
                {
                    "type": "added",
                    "section": "FileOnlySection",
                    "before": "",
                    "after": "Migrated 40 microservices across EU regions.",
                    "reason": "Recovered from LinkedIn export",
                    "fact_ids": ["F-510"],
                }
            )
            _write_json(ws / "changes.json", changes)

            # Spanish chat_language -> "De tus archivos" with file name & quote, never "Información nueva de tus respuestas" in that card.
            self.assertEqual(cv.diff(ws), [])
            doc_es = (ws / "elena_morales_cv_changes.html").read_text(encoding="utf-8")
            file_card = doc_es.split("<h2>FileOnlySection</h2>", 1)[1].split("</section>", 1)[0]
            self.assertIn("De tus archivos", file_card)
            self.assertIn("linkedin_&lt;script&gt;x()&lt;/script&gt;.csv", file_card)
            self.assertIn("Migrated 40 services &lt;script&gt;q()&lt;/script&gt;", file_card)
            self.assertNotIn("Información nueva de tus respuestas", file_card)
            self.assertNotIn("<script", doc_es.lower())

            # English chat_language -> "From your files", never "New information from your answers" in that card.
            cfg = json.loads((ws / "config.json").read_text(encoding="utf-8"))
            cfg["chat_language"] = "en"
            _write_json(ws / "config.json", cfg)
            self.assertEqual(cv.diff(ws), [])
            doc_en = (ws / "elena_morales_cv_changes.html").read_text(encoding="utf-8")
            file_card_en = doc_en.split("<h2>FileOnlySection</h2>", 1)[1].split("</section>", 1)[0]
            self.assertIn("From your files", file_card_en)
            self.assertIn("linkedin_&lt;script&gt;x()&lt;/script&gt;.csv", file_card_en)
            self.assertNotIn("New information from your answers", file_card_en)

    def test_french_approximate_markers_and_one_page_cv_with_accents(self) -> None:
        import pypdf

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _write_json(
                ws / "config.json",
                {
                    "paper": "A4",
                    "cv_language": "fr",
                    "chat_language": "en",
                    "readback_quote": "Yes, everything in French is accurate.",
                },
            )
            (ws / "original.md").write_text(
                "Chloé Lefèvre\n"
                "chloe.lefevre@example.com | Lyon, France\n"
                "Architecte Plateforme — Élan Cloud (2021 - 2025)\n"
                "Gestion d'une infrastructure critique.\n"
                "Python, Kubernetes\n"
                "Master Informatique, École Centrale\n",
                encoding="utf-8",
            )
            _write_json(
                ws / "facts.json",
                [
                    {
                        "id": "F-001",
                        "text": "Nom complet : Chloé Lefèvre",
                        "source": "cv",
                        "status": "confirmed",
                        "quote": "Chloé Lefèvre",
                    },
                    {
                        "id": "F-002",
                        "text": "Contact : chloe.lefevre@example.com, Lyon, France",
                        "source": "cv",
                        "status": "confirmed",
                        "quote": "chloe.lefevre@example.com | Lyon, France",
                        "topics": ["contact"],
                    },
                    {
                        "id": "F-003",
                        "text": "Cible Architecte Plateforme en France",
                        "source": "user",
                        "status": "confirmed",
                        "quote": "I target Platform Architect roles in France",
                        "topics": ["target_role", "target_market"],
                    },
                    {
                        "id": "F-004",
                        "text": "Architecte Plateforme chez Élan Cloud à Lyon de 2021 à 2025",
                        "source": "cv",
                        "status": "confirmed",
                        "quote": "Architecte Plateforme — Élan Cloud (2021 - 2025)",
                        "topics": ["role_identity"],
                        "role": "R-1",
                    },
                    {
                        "id": "F-005",
                        "text": "Réduit la latence d'environ 30% sur près de 1,2 M€ de budget avec autour de 12 ingénieurs",
                        "source": "user",
                        "status": "confirmed",
                        "quote": "cut latency by about 30% on roughly 1.2M EUR with around 12 engineers",
                        "approximate": True,
                        "topics": ["role_results"],
                        "role": "R-1",
                    },
                    {
                        "id": "F-006",
                        "text": "Maîtrise Python, Kubernetes, Terraform",
                        "source": "cv",
                        "status": "confirmed",
                        "quote": "Python, Kubernetes",
                        "topics": ["current_tools"],
                    },
                    {
                        "id": "F-007",
                        "text": "Master Informatique, École Centrale",
                        "source": "cv",
                        "status": "confirmed",
                        "quote": "Master Informatique, École Centrale",
                        "topics": ["education"],
                    },
                    {
                        "id": "F-008",
                        "text": "Certification AWS Solutions Architect",
                        "source": "file",
                        "file": "linkedin_fr.json",
                        "entry": "cert-1",
                        "status": "confirmed",
                        "quote": "AWS Solutions Architect",
                    },
                    {
                        "id": "F-009",
                        "text": "Publié « Déploiements zéro coupure » dans Revue Systèmes",
                        "source": "user",
                        "status": "confirmed",
                        "quote": "Published Déploiements zéro coupure in Revue Systèmes",
                    },
                    {
                        "id": "F-010",
                        "text": "Expérience antérieure : Ingénieure Systèmes chez Cœur Réseau (2018 – 2021)",
                        "source": "file",
                        "file": "ancien_cv.pdf",
                        "status": "confirmed",
                        "quote": "Ingénieure Systèmes — Cœur Réseau (2018 – 2021)",
                    },
                    {
                        "id": "F-011",
                        "text": "Français (natif), Anglais (courant)",
                        "source": "user",
                        "status": "confirmed",
                        "quote": "Native French, fluent English",
                    },
                ],
            )
            _write_json(
                ws / "gaps.json",
                [
                    {
                        "id": "G-001",
                        "topic": "employment_gaps",
                        "question": "Any employment gaps?",
                        "severity": "blocking",
                        "status": "answered",
                        "answer": "No employment gaps.",
                        "fact_ids": [],
                    },
                    {
                        "id": "G-002",
                        "topic": "contradictions",
                        "question": "Confirm timeline?",
                        "severity": "blocking",
                        "status": "answered",
                        "answer": "Timeline confirmed.",
                        "fact_ids": ["F-004"],
                    },
                ],
            )

            cv_data: dict[str, object] = {
                "name": {"text": "Chloé Lefèvre", "fact_ids": ["F-001"]},
                "contact": [
                    {"text": "chloe.lefevre@example.com", "fact_ids": ["F-002"]},
                    {"text": "Lyon, France", "fact_ids": ["F-002"]},
                ],
                "headline": {"text": "Architecte Plateforme", "fact_ids": ["F-004"]},
                "summary": {
                    "text": "Architecte plateforme pilotant environ 12 ingénieurs sur des systèmes critiques.",
                    "fact_ids": ["F-004", "F-005"],
                },
                "impact": [
                    {"text": "Latence réduite d'environ 30 % sur près de 1,2 M€ de budget.", "fact_ids": ["F-005"]}
                ],
                "experience": [
                    {
                        "role": "R-1",
                        "title": {"text": "Architecte Plateforme", "fact_ids": ["F-004"]},
                        "employer": {"text": "Élan Cloud", "fact_ids": ["F-004"]},
                        "location": {"text": "Lyon, France", "fact_ids": ["F-002", "F-004"]},
                        "dates": {"text": "2021 – 2025", "fact_ids": ["F-004"]},
                        "bullets": [
                            {
                                "text": "Piloté autour de 12 ingénieurs et économisé Près de 1,2 M€ (environ 30 %).",
                                "fact_ids": ["F-005"],
                            }
                        ],
                    }
                ],
                "earlier_career": {
                    "text": "Ingénieure Systèmes — Cœur Réseau (2018 – 2021)",
                    "fact_ids": ["F-010"],
                },
                "skills": [{"text": "Python, Kubernetes, Terraform", "fact_ids": ["F-006"]}],
                "education": [{"text": "Master Informatique, École Centrale", "fact_ids": ["F-007"]}],
                "certifications": [{"text": "AWS Solutions Architect", "fact_ids": ["F-008"]}],
                "publications": [{"text": "« Déploiements zéro coupure », Revue Systèmes", "fact_ids": ["F-009"]}],
                "languages": [{"text": "Français (natif), Anglais (courant)", "fact_ids": ["F-011"]}],
            }
            _write_json(ws / "cv.json", cv_data)
            self.assertEqual(cv.check(ws), [])
            self.assertEqual(cv.render(ws), [])

            out_pdf = ws / "chloe_lefevre_cv.pdf"
            self.assertTrue(out_pdf.is_file())
            reader = pypdf.PdfReader(str(out_pdf))
            self.assertEqual(len(reader.pages), 1)
            norm = " ".join((reader.pages[0].extract_text() or "").split())
            expected_tokens = (
                "Chloé Lefèvre",
                "RÉSUMÉ",
                "IMPACT CLÉ",
                "EXPÉRIENCE",
                "Élan Cloud",
                "EXPÉRIENCE ANTÉRIEURE",
                "Cœur Réseau",
                "COMPÉTENCES",
                "FORMATION",
                "École Centrale",
                "CERTIFICATIONS",
                "PUBLICATIONS",
                "LANGUES",
            )
            cursor = 0
            for token in expected_tokens:
                idx = norm.find(token, cursor)
                self.assertNotEqual(idx, -1, (token, norm))
                cursor = idx + len(token)

            # Unaccented/uppercase 'pres de' passes; unmarked or distant marker fails.
            cv_data["experience"][0]["bullets"] = [
                {"text": "Piloté PRES DE 12 ingénieurs.", "fact_ids": ["F-005"]}
            ]
            _write_json(ws / "cv.json", cv_data)
            self.assertEqual(cv.check(ws), [])

            cv_data["experience"][0]["bullets"] = [
                {"text": "Piloté 12 ingénieurs.", "fact_ids": ["F-005"]}
            ]
            _write_json(ws / "cv.json", cv_data)
            probs = cv.check(ws)
            self.assertTrue(any("12" in p and "approximate" in p for p in probs), probs)

    def test_french_personal_data_refusals_and_valid_lookalikes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            cfg = json.loads((ws / "config.json").read_text(encoding="utf-8"))
            cfg["cv_language"] = "fr"
            _write_json(ws / "config.json", cfg)

            # Refused French keys (accents and case insensitive).
            cv_keys = _make_passing_cv(ws)
            cv_keys["adresse"] = "12 rue des Lilas"
            cv_keys["Allée"] = "15 allée des Pins"
            cv_keys["date_de_naissance"] = "03/05/1980"
            cv_keys["Née_le"] = "3 mai 1980"
            cv_keys["situation_familiale"] = "Mariée"
            cv_keys["ÉTAT_CIVIL"] = "Célibataire"
            cv_keys["numéro_de_sécurité_sociale"] = "2 80 05"
            cv_keys["NIR"] = "2 80 05"
            cv_keys["Carte_nationale_d_identité"] = "123456"
            cv_keys["cni"] = "123456"
            _write_json(ws / "cv.json", cv_keys)
            key_probs = cv.check(ws)
            for key_name, category in (
                ("adresse", "street address"),
                ("Allée", "street address"),
                ("date_de_naissance", "date of birth"),
                ("Née_le", "date of birth"),
                ("situation_familiale", "marital status"),
                ("ÉTAT_CIVIL", "marital status"),
                ("numéro_de_sécurité_sociale", "national id"),
                ("NIR", "national id"),
                ("Carte_nationale_d_identité", "national id"),
                ("cni", "national id"),
            ):
                self.assertTrue(
                    any(key_name in p and category in p.lower() for p in key_probs),
                    (key_name, category, key_probs),
                )

            refused_items = [
                ("bullet", "12 rue des Lilas, 75011 Paris", "street address"),
                ("contact", "12 RUE DES LILAS, 75011 PARIS", "street address"),
                ("location", "8 avenue Victor Hugo, Lyon", "street address"),
                ("bullet", "4 bis impasse des Roses", "street address"),
                ("bullet", "5 boulevard des Érables, Lille", "street address"),
                ("bullet", "3 place de la Gare, Nantes", "street address"),
                ("bullet", "7 chemin du Moulin, Toulouse", "street address"),
                ("bullet", "15 allée des Pins, 69003 Lyon", "street address"),
                ("bullet", "15 allee des Pins", "street address"),
                ("bullet", "15 allee des pins, 69003 lyon", "street address"),
                ("bullet", "10 quai des Brumes, Rouen", "street address"),
                ("bullet", "20 cours Lafayette, 69003 Lyon", "street address"),
                ("bullet", "Date de naissance : 3 mai 1980", "date of birth"),
                ("summary", "DATE DE NAISSANCE : 3 MAI 1980", "date of birth"),
                ("bullet", "Née le 3 mai 1980", "date of birth"),
                ("bullet", "Nee le 1er aout 1980", "date of birth"),
                ("bullet", "Né en 1980", "date of birth"),
                ("bullet", "Ne en 1980", "date of birth"),
                ("bullet", "Entreprise née en 2015", "date of birth"),
                ("bullet", "Situation familiale : mariée", "marital status"),
                ("bullet", "État civil : célibataire", "marital status"),
                ("bullet", "Etat civil : celibataire", "marital status"),
                ("contact", "Marié", "marital status"),
                ("contact", "mariée", "marital status"),
                ("contact", "Célibataire", "marital status"),
                ("contact", "CELIBATAIRE", "marital status"),
                ("bullet", "Numéro de sécurité sociale : 2 80 05", "national id"),
                ("bullet", "Numero de securite sociale : 2 80 05", "national id"),
                ("bullet", "NIR : 2 80 05 75 116 042", "national id"),
                ("bullet", "Carte nationale d'identité : 123456789", "national id"),
                ("bullet", "Carte nationale d'identite n° 123456789", "national id"),
                ("bullet", "CNI : 123456789", "national id"),
                ("contact", "Numéro de sécurité sociale", "national id"),
                ("contact", "Carte nationale d'identité", "national id"),
                ("contact", "NIR", "national id"),
                ("contact", "CNI", "national id"),
            ]
            base_facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))
            for target, text, expected in refused_items:
                with self.subTest(target=target, text=text):
                    facts = list(base_facts) + [
                        {"id": "F-900", "text": text, "source": "user", "status": "confirmed", "quote": text}
                    ]
                    _write_json(ws / "facts.json", facts)
                    cv_data = _make_passing_cv(ws)
                    if target == "contact":
                        cv_data["contact"].append({"text": text, "fact_ids": ["F-900"]})
                    elif target == "location":
                        cv_data["experience"][0]["location"] = {"text": text, "fact_ids": ["F-900"]}
                    elif target == "summary":
                        cv_data["summary"] = {"text": text, "fact_ids": ["F-900"]}
                    else:
                        cv_data["experience"][0]["bullets"].append({"text": text, "fact_ids": ["F-900"]})
                    _write_json(ws / "cv.json", cv_data)
                    probs = cv.check(ws)
                    self.assertTrue(any(expected in p.lower() for p in probs), (text, probs))

            valid_bullets = [
                "Refonte du site La Rue Gourmande",
                "Mise en place de 3 équipes",
                "Animé 3 cours de management",
                "12 cours d'anglais donnés",
                "1re place au concours national",
                "2 places de marché lancées",
                "Lancement de 1 place de marché",
                "Gestion de 4 quais de chargement",
                "Entrepôt de 6 allées",
                "Mis en place 3 chemins critiques",
                "Projet en cours, 12 personnes",
                "Processus né en 2 semaines",
                "Lancement sur 3 marchés",
                "Modernisation du portail de la Sécurité sociale",
                "Took 3 place finishes",
                "Delivered migration in Omaha, NE 2021",
            ]
            facts = list(base_facts) + [
                {"id": f"F-{910 + i}", "text": b, "source": "user", "status": "confirmed", "quote": b}
                for i, b in enumerate(valid_bullets)
            ] + [
                {
                    "id": "F-950",
                    "text": "Email marie.moreau@example.com",
                    "source": "user",
                    "status": "confirmed",
                    "quote": "marie.moreau@example.com",
                }
            ]
            _write_json(ws / "facts.json", facts)
            cv_ok = _make_passing_cv(ws)
            cv_ok["contact"].append({"text": "marie.moreau@example.com", "fact_ids": ["F-950"]})
            cv_ok["experience"][0]["bullets"].extend(
                {"text": b, "fact_ids": [f"F-{910 + i}"]} for i, b in enumerate(valid_bullets)
            )
            _write_json(ws / "cv.json", cv_ok)
            self.assertEqual(cv.check(ws), [])

    def test_space_grouped_numbers_k_euro_and_milliards_across_languages(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            base_facts = json.loads((ws / "facts.json").read_text(encoding="utf-8"))

            passing_pairs = [
                ("Budget de 1 200 000 euros", "Budget de 1,2 million d'euros", False),
                ("Budget de 1\u00a0200\u00a0000 €", "Budget de 1,2 M€", False),
                ("Budget de 1\u202f200\u202f000 €", "Budget de 1.2M€", False),
                ("Budget 1 200 000 EUR", "Budget 1,200,000 EUR", False),
                ("Presupuesto de 1 200 000 EUR", "Presupuesto de 1.200.000 EUR", False),
                ("Économie de 600 000 euros", "Économie de 600 k€", False),
                ("Économie de 600\u202f000 €", "Économie de 600 K€", False),
                ("Volume de 2 milliards d'euros", "Volume de 2 Md€", False),
                ("Volume de 2,5 milliards d'euros", "Volume de 2,5 Mds€", False),
                ("Volume de 2 500 000 000 €", "Volume de 2.5 mds€", False),
                ("En 2019 100 personnes recrutées", "En 2019, 100 personnes recrutées", False),
                ("environ 1 200 000 euros", "Budget d'environ 1,2 M€", True),
                ("environ 600 000 euros", "Économie de pres de 600 k€", True),
            ]
            for fact_txt, item_txt, is_approx in passing_pairs:
                with self.subTest(fact=fact_txt, item=item_txt):
                    entry: dict[str, object] = {
                        "id": "F-960",
                        "text": fact_txt,
                        "source": "user",
                        "status": "confirmed",
                        "quote": fact_txt,
                    }
                    if is_approx:
                        entry["approximate"] = True
                    _write_json(ws / "facts.json", list(base_facts) + [entry])
                    cv_data = _make_passing_cv(ws)
                    cv_data["experience"][0]["bullets"].append({"text": item_txt, "fact_ids": ["F-960"]})
                    _write_json(ws / "cv.json", cv_data)
                    with contextlib.redirect_stderr(io.StringIO()):
                        self.assertEqual(cv.check(ws), [])

            failing_pairs = [
                ("Budget de 9 millions d'euros", "Budget de 12 M€", False, "12 M"),
                ("Budget 1 200 000 EUR", "Budget 200 000 EUR", False, "200 000"),
                ("En 2019 100 personnes", "Recruté 19 100 personnes en 2019", False, "19 100"),
                ("Volume de 2 Md€", "Volume de 2 M€", False, "2 M"),
                ("environ 1 200 000 euros", "Budget de 1,2 M€", True, "approximate"),
                ("environ 40 personnes et 3 équipes", "Environ 3 équipes de 40 personnes", True, "approximate"),
            ]
            for fact_txt, item_txt, is_approx, token in failing_pairs:
                with self.subTest(fact=fact_txt, item=item_txt):
                    entry = {
                        "id": "F-961",
                        "text": fact_txt,
                        "source": "user",
                        "status": "confirmed",
                        "quote": fact_txt,
                    }
                    if is_approx:
                        entry["approximate"] = True
                    _write_json(ws / "facts.json", list(base_facts) + [entry])
                    cv_data = _make_passing_cv(ws)
                    cv_data["experience"][0]["bullets"].append({"text": item_txt, "fact_ids": ["F-961"]})
                    _write_json(ws / "cv.json", cv_data)
                    with contextlib.redirect_stderr(io.StringIO()):
                        probs = cv.check(ws)
                    self.assertTrue(any(token in p for p in probs), (fact_txt, item_txt, probs))


class ModuleReviewFindingsTests(unittest.TestCase):
    def test_format_only_ignores_only_standalone_rendered_section_headings(self) -> None:
        format_only_cases = [
            ("Experience\n- Led 5 people", "Led 5 people"),
            ("### EXPÉRIENCE\n• Led 5 people", "Led 5 people"),
            ("EDUCACIÓN:\nB.S. Computer Science", "B.S. Computer Science"),
            ("**Key Impact**\n- Cut latency 30%", "Cut latency 30%"),
            ("• Led 5 people", "Led 5 people"),
        ]
        for before, after in format_only_cases:
            with self.subTest(before=before):
                disp, counted = cv._classify_change(
                    {"type": "changed", "section": "Experience", "before": before, "after": after}
                )
                self.assertEqual((disp, counted), ("format_only", True))

        changed_cases = [
            ("Volunteer: Treasurer at Red Club", "Treasurer at Red Club", "<del>Volunteer</del>"),
            ("Volunteer\nFirefighter", "Firefighter", "<del>Volunteer</del>"),
            ("### Director of Sales\nLed 5 people", "Led 5 people", "<del>### Director of Sales</del>"),
            ("# 1 seller in Spain\nLed 5 people", "Led 5 people", "<del># 1 seller in Spain</del>"),
            ("Courses: Kubernetes", "Kubernetes", "<del>Courses</del>"),
            ("Profile\nmanager", "manager", "<del>Profile</del>"),
            ("Profile / manager", "manager", "<del>Profile</del>"),
            ("Experience: Led 5 people", "Led 5 people", "<del>Experience</del>"),
            ("Summary: Platform engineer", "Platform engineer", "<del>Summary</del>"),
            ("- Skills\n- Python", "Python", "<del>Skills</del>"),
        ]
        for before, after, expected_del in changed_cases:
            with self.subTest(before=before):
                entry = {
                    "type": "changed",
                    "section": "Experience",
                    "before": before,
                    "after": after,
                    "reason": "Removed words",
                    "fact_ids": ["F-1"],
                }
                disp, counted = cv._classify_change(entry)
                self.assertEqual((disp, counted), ("changed", True))
                page = cv._build_diff_html("Claire Martin", "en", [entry], {})
                self.assertIn('<span class="badge">Changed</span>', page)
                self.assertIn(expected_del, page)

        # Changing a non-rendered heading into an active heading is also 'changed', not hidden.
        self.assertEqual(
            cv._classify_change({"type": "changed", "section": "Experience", "before": "Volunteer", "after": "EXPERIENCE"}),
            ("changed", True),
        )

    def test_french_magnitudes_scale_with_or_without_currency_and_mds_stays_word(self) -> None:
        def chk(item_txt: str, fact_txt: str) -> list[str]:
            probs: list[str] = []
            facts = {"F-1": {"id": "F-1", "text": fact_txt, "status": "confirmed", "source": "user", "quote": fact_txt}}
            with contextlib.redirect_stderr(io.StringIO()):
                cv._check_cv_item({"text": item_txt, "fact_ids": ["F-1"]}, "cv.json (experience[0].bullets[0])", facts, probs)
            return probs

        base_fact = "Camille served 2 clients and 600 users"
        for bad_item in (
            "2 mille clients",
            "600 mille users",
            "600 milles users",
            "2 milliers de clients",
            "2 centaines de clients",
            "2 mille milliards",
            "2 Md de requêtes",
            "2 Mds users",
            "2 Mrd €",
            "2 Mrds de lignes",
            "2 md de requêtes",
        ):
            with self.subTest(refused=bad_item):
                self.assertTrue(chk(bad_item, base_fact), bad_item)

        self.assertTrue(chk("2 mille milliards d'octets", "2000 octets"))

        for item_txt, fact_txt in (
            ("2 mille clients", "2000 clients"),
            ("600 mille utilisateurs", "600 000 utilisateurs"),
            ("600 milles utilisateurs", "600 000 utilisateurs"),
            ("2 milliers de clients", "2 000 clients"),
            ("1 millier de serveurs", "1000 serveurs"),
            ("2 centaines de clients", "200 clients"),
            ("1 centaine d'agences", "100 agences"),
            ("3 centaines de milliers de dossiers", "300 000 dossiers"),
            ("2 mille milliards d'octets", "2 000 milliards d'octets"),
            ("2 Md de requêtes", "2 000 000 000 requêtes"),
            ("2 Mds users", "2 billions users"),
            ("2 Mrd €", "2 milliards d'euros"),
            ("2,5 Mrds de requêtes", "2 500 000 000 requêtes"),
            ("2 Md€", "2 milliards d'euros"),
            ("2 clients", base_fact),
            ("40 MDs", "40 medical doctors"),
            ("Paid 12 MDs €500 stipend", "Paid 12 medical directors €500 stipend"),
            ("Partnered with 3 MD leads", "Partnered with 3 managing directors"),
            ("Optimised 600 miles of fibre routes", "Optimised 600 miles of fibre routes"),
            ("Cut per-call cost to 2 cents", "Cut per-call cost to 2 cents"),
            ("Procesó 200 mil solicitudes diarias", "Procesó 200.000 solicitudes diarias"),
        ):
            with self.subTest(accepted=item_txt):
                self.assertEqual(chk(item_txt, fact_txt), [])

    def test_street_birth_secu_marital_refusals_and_cni_nir_tech_phrases_accepted(self) -> None:
        def chk(text: str, *, is_contact: bool = False, is_location: bool = False) -> list[str]:
            probs: list[str] = []
            facts = {"F-1": {"id": "F-1", "text": text, "status": "confirmed", "source": "user", "quote": text}}
            with contextlib.redirect_stderr(io.StringIO()):
                cv._check_cv_item(
                    {"text": text, "fact_ids": ["F-1"]},
                    "cv.json (x.about)",
                    facts,
                    probs,
                    is_contact=is_contact,
                    is_location=is_location,
                )
            return probs

        refused_anywhere = [
            ("12 bd Voltaire", "street address"),
            ("12, bd. Haussmann", "street address"),
            ("12 BD VOLTAIRE", "street address"),
            ("12, av. des Lilas 69003 Lyon", "street address"),
            ("8 Av. Victor Hugo", "street address"),
            ("15 av. des pins", "street address"),
            ("Né à Lyon le 3 mai 1980", "date of birth"),
            ("Née à Marseille, 12/04/1985", "date of birth"),
            ("Né à Nantes en 1980", "date of birth"),
            ("Né le : 03/05/1980", "date of birth"),
            ("Née le: 1er juin 1982", "date of birth"),
            ("Lieu et date de naissance : Lyon, 1980", "date of birth"),
            ("Born in Leeds on 3 May 1980", "date of birth"),
            ("Born in Dublin, May 3, 1980", "date of birth"),
            ("Born on: 1980-05-03", "date of birth"),
            ("Born: 03/05/1980", "date of birth"),
            ("Born in Austin in 1984", "date of birth"),
            ("Nacido en Madrid el 3 de mayo de 1980", "date of birth"),
            ("Nacida en Sevilla, 03/05/1980", "date of birth"),
            ("Nacido el : 03/05/1980", "date of birth"),
            ("Lugar y fecha de nacimiento: Bilbao, 1980", "date of birth"),
            ("N° de sécu : 1 85 05 78 006 084", "national id"),
            ("N° de sécu 1 85 05 78 006 084", "national id"),
            ("Numéro de sécu 2 80 05 75 116 042", "national id"),
            ("Sécu : 1 85 05 78 006 084", "national id"),
            ("N° SS : 185057800608436", "national id"),
            ("N° SS 1 85 05 78 006 084", "national id"),
            ("N° de SS : 185057800608436", "national id"),
            ("CNI : 12345", "national id"),
            ("CNI 120575100234", "national id"),
            ("CNI X4RTBPFW4", "national id"),
            ("NIR : 900", "national id"),
            ("NIR 1 85 05 78 006 084", "national id"),
            ("NIR 280052A116042", "national id"),
            ("Marié, 2 enfants", "marital status"),
            ("Mariée, deux enfants", "marital status"),
            ("Marie, 2 enfants", "marital status"),
            ("Marié sans enfant", "marital status"),
            ("Célibataire, sans enfant", "marital status"),
            ("Married, 2 children", "marital status"),
            ("Married with two kids", "marital status"),
            ("Single, no children", "marital status"),
            ("Casado, 2 hijos", "marital status"),
            ("Casada con dos hijos", "marital status"),
        ]
        for bad_txt, category in refused_anywhere:
            with self.subTest(refused=bad_txt):
                probs = chk(bad_txt)
                self.assertTrue(any(category in p.lower() for p in probs), (bad_txt, probs))

        for loc_addr in ("45 Park Av.", "120 Sunset Bd.", "Av. Reforma 222", "Bd. Los Próceres 40"):
            with self.subTest(location=loc_addr):
                probs = chk(loc_addr, is_location=True)
                self.assertTrue(any("street address" in p.lower() for p in probs), (loc_addr, probs))

        for contact_id in ("N° de sécu", "N° SS"):
            with self.subTest(contact=contact_id):
                probs = chk(contact_id, is_contact=True)
                self.assertTrue(any("national id" in p.lower() for p in probs), (contact_id, probs))

        accepted_sentences = [
            "Upgraded CNI 1.0 plugins",
            "Migrated cluster to CNI 0.4.0 bridge",
            "Calibrated NIR 900 sensors",
            "Measured NIR 1000-2500 nm reflectance",
            "Projet né à Lyon en 2015",
            "Initiative born in Leeds in 2018",
            "Proyecto nacido en Madrid en 2019",
            "Cloud-born platform launched in 2021",
            "Married 2 datasets into one",
            "Single, unified control plane for 6 teams",
            "Separated, isolated staging clusters",
            "Marie Moreau",
            "Built SS 7 signalling",
            "Resolved no SS regressions across 4 releases",
            "Led 12 BD managers across EMEA",
            "Migrated 4 BD PostgreSQL critiques",
            "Installed 12 AV conference rooms",
            "Integró 5 pasarelas de pago en España y México",
        ]
        for ok_txt in accepted_sentences:
            with self.subTest(accepted=ok_txt):
                self.assertEqual(chk(ok_txt), [], ok_txt)


class SecondReviewFindingsTests(unittest.TestCase):
    def test_render_and_diff_refuse_to_overwrite_unmarked_existing_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            _make_passing_gate(ws)
            _make_passing_cv(ws)
            _make_passing_changes(ws)

            out_pdf = ws / "elena_morales_cv.pdf"
            out_html = ws / "elena_morales_cv_changes.html"
            user_pdf = b"%PDF-1.4 my own original"
            user_html = "<!DOCTYPE html><html><head><title>Notes</title></head><body>My own file</body></html>\n"
            out_pdf.write_bytes(user_pdf)
            out_html.write_text(user_html, encoding="utf-8")
            before_files = sorted(p.name for p in ws.iterdir())

            err_r = io.StringIO()
            with contextlib.redirect_stderr(err_r):
                rc_r = cv.main(["render", str(ws)])
            self.assertEqual(rc_r, 1)
            self.assertIn("elena_morales_cv.pdf", err_r.getvalue())
            self.assertIn("move or rename", err_r.getvalue().lower())
            self.assertEqual(out_pdf.read_bytes(), user_pdf)
            self.assertEqual(sorted(p.name for p in ws.iterdir()), before_files)

            err_d = io.StringIO()
            with contextlib.redirect_stderr(err_d):
                rc_d = cv.main(["diff", str(ws)])
            self.assertEqual(rc_d, 1)
            self.assertIn("elena_morales_cv_changes.html", err_d.getvalue())
            self.assertIn("move or rename", err_d.getvalue().lower())
            self.assertEqual(out_html.read_text(encoding="utf-8"), user_html)
            self.assertEqual(sorted(p.name for p in ws.iterdir()), before_files)

            # Once moved aside, render and diff write marked outputs and can overwrite their own files.
            out_pdf.rename(ws / "user_original.pdf")
            out_html.rename(ws / "user_original.html")
            self.assertEqual(cv.render(ws), [])
            self.assertEqual(cv.diff(ws), [])
            self.assertEqual(cv.render(ws), [])
            self.assertEqual(cv.diff(ws), [])
            self.assertEqual((ws / "user_original.pdf").read_bytes(), user_pdf)
            self.assertEqual((ws / "user_original.html").read_text(encoding="utf-8"), user_html)

    def test_birth_french_ssn_french_streets_and_valid_lookalikes(self) -> None:
        def chk(text: str, *, is_contact: bool = False) -> list[str]:
            probs: list[str] = []
            facts = {"F-1": {"id": "F-1", "text": text, "status": "confirmed", "source": "user", "quote": text}}
            with contextlib.redirect_stderr(io.StringIO()):
                cv._check_cv_item({"text": text, "fact_ids": ["F-1"]}, "cv.json (x)", facts, probs, is_contact=is_contact)
            return probs

        for ssn in ("SS 1 85 05 75 116 001 42", "185057511600142"):
            with self.subTest(ssn=ssn):
                self.assertTrue(any("national id" in p.lower() for p in chk(ssn)), ssn)

        for birth in (
            "Born in St. Louis, 1990",
            "Born in Washington, D.C., 1990",
            "Birth place: Leeds, 1990",
            "Birth year: 1990",
            "Year of birth 1990",
            "YOB: 1990",
            "Fecha nac: 03/05/1990",
            "Año de nacimiento 1990",
            "Madrid-born, 3 May 1990",
        ):
            with self.subTest(birth=birth):
                self.assertTrue(any("date of birth" in p.lower() for p in chk(birth)), birth)

        for street in (
            "12 route de Lyon",
            "Route de Genève 12",
            "Rue de la Gare, 12",
            "12 bld Voltaire",
            "12 bd haussmann",
            "Grand-Rue 4",
            "12 faubourg Saint-Antoine",
        ):
            with self.subTest(street=street):
                self.assertTrue(any("street address" in p.lower() for p in chk(street, is_contact=True)), street)

        for valid_item in (
            "Took over 5 services in 2021",
            "Born in Kubernetes, migrated in 2021",
            "Secu : 3 audits passés",
            "Built route planning for 12 cities",
            "Route de vente: 12 clients",
            "Closed 12 Bd Deals",
        ):
            with self.subTest(valid=valid_item):
                self.assertEqual(chk(valid_item), [], valid_item)

        for valid_contact in ("+41 21 555 01 02", "Lyon, France", "Leeds, UK"):
            with self.subTest(contact=valid_contact):
                self.assertEqual(chk(valid_contact, is_contact=True), [], valid_contact)

    def test_bounds_negated_anywhere_before_or_verb_particle_over_refused(self) -> None:
        def chk_bound(item_txt: str, fact_txt: str) -> list[str]:
            probs: list[str] = []
            facts = {
                "F-1": {
                    "id": "F-1",
                    "text": fact_txt,
                    "status": "confirmed",
                    "source": "user",
                    "quote": fact_txt,
                    "approximate": True,
                }
            }
            with contextlib.redirect_stderr(io.StringIO()):
                cv._check_cv_item({"text": item_txt, "fact_ids": ["F-1"]}, "cv.json (x)", facts, probs)
            return probs

        for item_txt, fact_txt in (
            ("más de 5 clientes", "no hay más de 5 clientes"),
            ("plus de 5 clients", "n'a jamais eu plus de 5 clients"),
            ("plus de 5 clients", "rien de plus de 5 clients"),
            ("more than 5 clients", "not much more than 5 clients"),
            ("under 5 clients", "nowhere near under 5 clients"),
            ("over 5 services", "took over 5 services"),
            ("over 5 engineers", "handed over 5 engineers"),
        ):
            with self.subTest(item=item_txt, fact=fact_txt):
                self.assertTrue(chk_bound(item_txt, fact_txt), (item_txt, fact_txt))

        self.assertEqual(chk_bound("over 5 services", "managed over 5 services"), [])
        self.assertEqual(chk_bound("under 5 ms", "kept latency under 5 ms"), [])

    def test_uppercase_md_euro_scales_as_milliards_while_mds_stays_word(self) -> None:
        def chk_num(item_txt: str, fact_txt: str) -> list[str]:
            probs: list[str] = []
            facts = {"F-1": {"id": "F-1", "text": fact_txt, "status": "confirmed", "source": "user", "quote": fact_txt}}
            with contextlib.redirect_stderr(io.StringIO()):
                cv._check_cv_item({"text": item_txt, "fact_ids": ["F-1"]}, "cv.json (x)", facts, probs)
            return probs

        self.assertTrue(chk_num("2 MD€ de budget", "Had 2 clients"))
        self.assertEqual(chk_num("2 MD€ de budget", "2 milliards d'euros"), [])
        self.assertEqual(chk_num("40 MDs", "40 medical doctors"), [])

    def test_entry_whose_heading_moved_to_another_section_is_changed(self) -> None:
        moved_with_body = {
            "type": "changed",
            "section": "Experience",
            "before": "Experience\nEngineer at Acme",
            "after": "Education\nEngineer at Acme",
            "reason": "Moved entry section heading",
            "fact_ids": ["F-1"],
        }
        self.assertEqual(cv._classify_change(moved_with_body), ("changed", True))
        self.assertEqual(
            cv._classify_change({"type": "changed", "section": "Education", "before": "Experience", "after": "Education"}),
            ("changed", True),
        )
        self.assertEqual(
            cv._classify_change(
                {"type": "changed", "section": "Experience", "before": "Experience\nEngineer at Acme", "after": "EXPERIENCIA\nEngineer at Acme"}
            ),
            ("format_only", True),
        )

    def test_patterns_finish_under_one_second_on_5000_spaces(self) -> None:
        import time

        for prefix in ("12 cours", "12 rue", "rue", "calle Mayor", "born in", "ssn", "Marié et"):
            text = prefix + (" " * 5000) + "x"
            facts = {"F-1": {"id": "F-1", "text": text, "status": "confirmed", "source": "user", "quote": text}}
            t0 = time.time()
            with contextlib.redirect_stderr(io.StringIO()):
                cv._check_cv_item({"text": text, "fact_ids": ["F-1"]}, "cv.json (x)", facts, [], is_contact=True)
            elapsed = time.time() - t0
            self.assertLess(elapsed, 1.0, (prefix, elapsed))


if __name__ == "__main__":
    unittest.main()
