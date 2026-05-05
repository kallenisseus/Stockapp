import json
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from ai_chat.models import CompanyAnalysisSummary, CompanyAnalysisSummaryVersion, CompanyScenarioSummary
import ai_chat.services.assistant as assistant_service
import ai_chat.services.stock_overview_ai as company_analysis_service
from ai_chat.services.assistant import (
    build_home_ai_answer,
    build_home_prediction_answer,
    build_stock_ai_answer,
)
from ai_chat.services.prediction_ai.enforce import (
    build_constraint_state,
    enforce_llm_recommendation,
)
from ai_chat.services.prediction_ai.render import (
    _normalize_key_factors,
    build_prediction_payload,
)
from ai_chat.services.ai_common.openai_client import OpenAIChatError, openai_chat_completion
from ai_chat.services.prediction_ai.store import (
    ensure_stock_memory_for_company,
    update_stock_memory_from_prediction,
)
from ai_chat.services.stock_scenario_ai.service import ensure_company_scenario_summary
from news.models import CompanyIntelligenceItem, GlobalIntelligenceItem
from search.models import Company


class AIChatEndpointTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.user = user_model.objects.create_user(username="chat-user", password="secret-pass-123")
        self.company = Company.objects.create(
            ticker="TEST",
            name="Test Company",
            sector="Tech",
            market="Nasdaq Stockholm",
            country="Sweden",
        )

    @patch("ai_chat.views.build_stock_ai_answer")
    def test_stock_ai_endpoint_passes_question_and_history(self, build_stock_ai_answer_mock):
        build_stock_ai_answer_mock.return_value = {
            "answer": "Stock answer",
            "disclaimer": "this is ai, do your own research.",
            "mode": "llm",
            "model": "gpt-test",
        }

        payload = {
            "question": "Explain forward P/E",
            "history": [
                {"role": "user", "content": "Previous question"},
                {"role": "assistant", "content": "Previous answer"},
            ],
        }
        response = self.client.post(
            reverse("ask_stock_ai", args=[self.company.ticker]),
            data=payload,
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        build_stock_ai_answer_mock.assert_called_once()
        _company, question, _currency = build_stock_ai_answer_mock.call_args.args
        self.assertEqual(question, "Explain forward P/E")
        self.assertEqual(
            build_stock_ai_answer_mock.call_args.kwargs["history"],
            payload["history"],
        )

    @patch("ai_chat.views.build_home_ai_answer")
    def test_home_ai_endpoint_passes_question_and_history(self, build_home_ai_answer_mock):
        build_home_ai_answer_mock.return_value = {
            "answer": "Home answer",
            "disclaimer": "this is ai, do your own research.",
            "mode": "llm",
            "model": "gpt-test",
        }

        payload = {
            "question": "Summarize homepage stocks",
            "history": [{"role": "user", "content": "Earlier"}],
        }
        response = self.client.post(
            reverse("ask_home_ai"),
            data=payload,
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        build_home_ai_answer_mock.assert_called_once()
        _companies, question, _currency = build_home_ai_answer_mock.call_args.args
        self.assertEqual(question, "Summarize homepage stocks")
        self.assertEqual(
            build_home_ai_answer_mock.call_args.kwargs["history"],
            payload["history"],
        )

    @patch("ai_chat.views.refresh_global_intelligence_if_stale")
    @patch("ai_chat.views.build_home_prediction_answer")
    def test_home_prediction_endpoint_passes_user_and_history(
        self,
        build_home_prediction_answer_mock,
        refresh_global_intelligence_if_stale_mock,
    ):
        build_home_prediction_answer_mock.return_value = {
            "answer": "Prediction answer",
            "disclaimer": "this is ai, do your own research.",
            "mode": "llm",
            "model": "gpt-test",
        }
        self.client.force_login(self.user)

        payload = {
            "history": [{"role": "assistant", "content": "Earlier context"}],
        }
        response = self.client.post(
            reverse("ask_home_prediction"),
            data=payload,
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        build_home_prediction_answer_mock.assert_called_once()
        refresh_global_intelligence_if_stale_mock.assert_called_once_with(force=True)
        passed_user, _companies, _currency = build_home_prediction_answer_mock.call_args.args
        self.assertEqual(passed_user, self.user)
        self.assertEqual(
            build_home_prediction_answer_mock.call_args.kwargs["history"],
            payload["history"],
        )

    def test_endpoints_require_question(self):
        stock_response = self.client.post(
            reverse("ask_stock_ai", args=[self.company.ticker]),
            data={},
            content_type="application/json",
        )
        home_response = self.client.post(
            reverse("ask_home_ai"),
            data={},
            content_type="application/json",
        )

        self.assertEqual(stock_response.status_code, 400)
        self.assertEqual(home_response.status_code, 400)

    def test_home_prediction_requires_authentication(self):
        response = self.client.post(
            reverse("ask_home_prediction"),
            data={},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 401)


class AIAssistantServiceTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.user = user_model.objects.create_user(username="svc-user", password="secret-pass-123")
        self.company = Company.objects.create(
            ticker="SVC",
            name="Service Company",
            sector="Tech",
            market="Nasdaq Stockholm",
            country="Sweden",
        )

    @patch("ai_chat.services.assistant._call_llm_with_context", side_effect=OpenAIChatError("down"))
    @patch("ai_chat.services.assistant.build_stock_ai_context")
    def test_stock_ai_returns_unavailable_response_when_llm_fails(self, build_context_mock, _llm_call_mock):
        build_context_mock.return_value = {"company": {"ticker": self.company.ticker}}

        payload = build_stock_ai_answer(self.company, "question", "USD", history=[])

        self.assertEqual(payload["mode"], "unavailable")
        self.assertIn("temporarily unavailable", payload["answer"])
        self.assertNotIn("llm_error", payload)

    @patch("ai_chat.services.assistant._call_llm_with_context", side_effect=OpenAIChatError("down"))
    @patch("ai_chat.services.assistant.build_home_ai_context")
    def test_home_ai_returns_unavailable_response_when_llm_fails(self, build_context_mock, _llm_call_mock):
        build_context_mock.return_value = {"stocks": []}

        payload = build_home_ai_answer([self.company], "question", "USD", history=[])

        self.assertEqual(payload["mode"], "unavailable")
        self.assertIn("temporarily unavailable", payload["answer"])
        self.assertNotIn("llm_error", payload)

    def _compact_prediction_context(self, *, cash="1000.00", total="1000.00", shares="0", price="123.45"):
        return {
            "portfolio": {
                "available_cash": cash,
                "total_value": total,
                "currency": "USD",
            },
            "stocks": [
                {
                    "ticker": "SVC",
                    "static_overview": {"what_company_does": "Service Company builds software."},
                    "current_position": {
                        "shares": shares,
                        "allocation_pct": "0",
                        "unrealized_pct": "0",
                    },
                    "market_context": {
                        "current_price": price,
                        "return_1d": "1.0",
                        "return_1w": "2.0",
                        "return_1m": "3.0",
                        "return_3m": "4.0",
                        "forward_pe": "18.0",
                        "volatility_20d": "medium",
                    },
                    "fresh_events": {"important_company_news": [], "latest_report": {}, "insider_trades": []},
                    "rolling_thesis": {"state": "stable", "summary": "Stable thesis.", "watch_triggers": []},
                }
            ],
            "previous_prediction_thesis": {},
            "policy": {"holding_horizon_days": {"min": 5, "max": 20}},
        }

    def _compact_llm_payload(self, *, action_type="buy", actions=None):
        return {
            "recommendation": {
                "action_type": action_type,
                "actions": actions if actions is not None else [{"ticker": "SVC", "action": action_type}],
                "summary": "Buy setup is stronger than staying in cash.",
                "why_this_action": "Fresh evidence supports the selected action.",
                "why_not_the_alternatives": "The alternatives have weaker near-term evidence.",
                "key_evidence": ["SVC has the clearest compact decision context."],
                "main_risk": "Trend can reverse.",
                "what_would_change_my_view": ["A clear breakdown in setup."],
            },
            "new_prediction_thesis": {
                "state": action_type,
                "summary": "SVC is the active candidate.",
                "portfolio_watch_triggers": ["SVC weakens"],
            },
            "per_stock_thesis_updates": [
                {
                    "ticker": "SVC",
                    "state": "stable",
                    "summary": "Stable thesis.",
                    "watch_triggers": ["fresh evidence changes"],
                }
            ],
        }

    @patch("ai_chat.services.prediction_ai.service.run_prediction_llm_decision", side_effect=OpenAIChatError("down"))
    @patch("ai_chat.services.prediction_ai.service.build_prediction_context")
    def test_home_prediction_returns_failed_payload_when_llm_fails(self, build_context_mock, _llm_call_mock):
        build_context_mock.return_value = self._compact_prediction_context()

        payload = build_home_prediction_answer(self.user, [self.company], "USD", history=[])

        self.assertEqual(payload["mode"], "failed")
        self.assertIsNone(payload["prediction"])
        self.assertIn("Failed to generate prediction", payload["answer"])

    @patch("ai_chat.services.prediction_ai.service.store_llm_prediction_result")
    @patch("ai_chat.services.prediction_ai.service.run_prediction_llm_decision")
    @patch("ai_chat.services.prediction_ai.service.build_prediction_context")
    def test_home_prediction_uses_llm_decision_then_backend_sizes_whole_shares(
        self,
        build_context_mock,
        llm_call_mock,
        store_result_mock,
    ):
        build_context_mock.return_value = self._compact_prediction_context()
        llm_call_mock.return_value = {
            "parsed": self._compact_llm_payload(action_type="buy"),
            "mode": "llm",
            "model": "gpt-test",
        }
        store_result_mock.return_value = {}

        payload = build_home_prediction_answer(self.user, [self.company], "USD", history=[])

        self.assertEqual(payload["mode"], "llm")
        recommendation = payload["prediction"]["recommendation"]
        self.assertEqual(recommendation["action_type"], "buy")
        self.assertEqual(recommendation["actions"][0]["ticker"], "SVC")
        self.assertEqual(recommendation["actions"][0]["quantity"], "2")
        self.assertTrue(any("SVC" in factor for factor in recommendation["key_evidence"]))
        store_result_mock.assert_called_once()

    @patch("ai_chat.services.prediction_ai.service.store_llm_prediction_result")
    @patch("ai_chat.services.prediction_ai.service.run_prediction_llm_decision")
    @patch("ai_chat.services.prediction_ai.service.build_prediction_context")
    def test_home_prediction_rejects_impossible_llm_action_and_returns_no_action(
        self,
        build_context_mock,
        llm_call_mock,
        store_result_mock,
    ):
        build_context_mock.return_value = self._compact_prediction_context(cash="20.00", total="270.00", shares="2", price="100.00")
        llm_call_mock.return_value = {
            "parsed": self._compact_llm_payload(
                action_type="buy",
                actions=[{"ticker": "XXXX", "action": "buy"}],
            ),
            "mode": "llm",
            "model": "gpt-test",
        }
        store_result_mock.return_value = {}

        payload = build_home_prediction_answer(self.user, [self.company], "USD", history=[])

        recommendation = payload["prediction"]["recommendation"]
        self.assertEqual(payload["mode"], "llm")
        self.assertEqual(recommendation["action_type"], "no_action")
        self.assertEqual(recommendation["actions"][0]["ticker"], "CASH")
        self.assertEqual(recommendation["actions"][0]["quantity"], "0")


class StockDecisionMemoryTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.user = user_model.objects.create_user(username="memory-user", password="secret-pass-123")
        self.company = Company.objects.create(
            ticker="MEM",
            name="Memory Company",
            sector="Tech",
            market="Nasdaq Stockholm",
            country="Sweden",
        )

    @patch("ai_chat.services.prediction_ai.store.build_stock_ai_context")
    def test_ensure_stock_memory_creates_baseline_with_company_and_global_context(self, build_context_mock):
        build_context_mock.return_value = {
            "company": {"ticker": self.company.ticker, "sector": "Tech"},
            "performance": {"1m": "2.10", "3m": "4.30"},
            "valuation": {"forward_pe": "19.40"},
            "summary": "Momentum is positive with stable valuation.",
        }
        CompanyIntelligenceItem.objects.create(
            company=self.company,
            category=CompanyIntelligenceItem.CATEGORY_NEWS,
            title="Company news headline",
            url="https://example.com/company-news",
            source="Example News",
            item_date=date(2026, 4, 10),
        )
        CompanyIntelligenceItem.objects.create(
            company=self.company,
            category=CompanyIntelligenceItem.CATEGORY_REPORTS,
            title="Quarterly filing",
            url="https://example.com/company-report",
            source="SEC",
            item_date=date(2026, 4, 9),
        )
        CompanyIntelligenceItem.objects.create(
            company=self.company,
            category=CompanyIntelligenceItem.CATEGORY_INSIDER,
            title="Insider buy by CFO",
            url="https://example.com/insider-1",
            source="FI",
            item_date=date(2026, 4, 11),
        )
        CompanyIntelligenceItem.objects.create(
            company=self.company,
            category=CompanyIntelligenceItem.CATEGORY_INSIDER,
            title="Insider sell by board member",
            url="https://example.com/insider-2",
            source="FI",
            item_date=date(2026, 4, 12),
        )
        CompanyIntelligenceItem.objects.create(
            company=self.company,
            category=CompanyIntelligenceItem.CATEGORY_INSIDER,
            title="Insider transaction filing",
            url="https://example.com/insider-3",
            source="SEC",
            item_date=date(2026, 4, 13),
        )
        CompanyIntelligenceItem.objects.create(
            company=self.company,
            category=CompanyIntelligenceItem.CATEGORY_INSIDER,
            title="Older insider item",
            url="https://example.com/insider-older",
            source="SEC",
            item_date=date(2026, 4, 7),
        )
        GlobalIntelligenceItem.objects.create(
            category=GlobalIntelligenceItem.CATEGORY_MACRO,
            title="Macro headline",
            url="https://example.com/macro-news",
            source="Reuters",
            summary="Macro background text",
            impact_summary="Rates remain steady",
            item_date=date(2026, 4, 8),
        )

        memory = ensure_stock_memory_for_company(self.user, self.company, "USD")

        self.assertTrue(memory.is_baseline_ready)
        self.assertIn("Baseline thesis", memory.baseline_thesis)
        self.assertIn("Company news headline", memory.latest_company_news_summary)
        self.assertEqual(len(memory.latest_insider_trades_summaries), 3)
        self.assertEqual(memory.latest_insider_trades_summaries[0]["title"], "Insider transaction filing")
        self.assertEqual(len(memory.latest_global_news_summaries), 1)
        self.assertEqual(memory.latest_global_news_summaries[0]["title"], "Macro headline")

    @patch("ai_chat.services.prediction_ai.store.build_stock_ai_context")
    def test_update_stock_memory_from_prediction_stores_latest_decision_fields(self, build_context_mock):
        build_context_mock.return_value = {
            "company": {"ticker": self.company.ticker, "sector": "Tech"},
            "performance": {"1m": "2.10", "3m": "4.30"},
            "valuation": {"forward_pe": "19.40"},
            "summary": "Momentum is positive with stable valuation.",
        }
        CompanyIntelligenceItem.objects.create(
            company=self.company,
            category=CompanyIntelligenceItem.CATEGORY_NEWS,
            title="Company catalyst",
            url="https://example.com/company-catalyst",
            source="Example News",
            item_date=date(2026, 4, 11),
        )
        CompanyIntelligenceItem.objects.create(
            company=self.company,
            category=CompanyIntelligenceItem.CATEGORY_INSIDER,
            title="Insider filing event",
            url="https://example.com/insider-event",
            source="FI",
            item_date=date(2026, 4, 12),
        )
        GlobalIntelligenceItem.objects.create(
            category=GlobalIntelligenceItem.CATEGORY_MARKET,
            title="Market-wide move",
            url="https://example.com/market-news",
            source="Reuters",
            summary="Market summary",
            impact_summary="Risk-on sentiment",
            item_date=date(2026, 4, 12),
        )

        ensure_stock_memory_for_company(self.user, self.company, "USD")
        plan = {
            "recommendation": {
                "action_type": "buy",
                "why_this_is_good": "diversification",
                "actions": [
                    {"ticker": "MEM", "action": "buy", "quantity": "2.000000"},
                ],
            }
        }

        updated = update_stock_memory_from_prediction(
            self.user,
            [self.company],
            "USD",
            plan,
        )

        memory = self.user.stock_decision_contexts.get(company=self.company)
        self.assertEqual(memory.last_decision_type, "buy")
        self.assertEqual(memory.last_decision_reason, "diversification")
        self.assertEqual(len(memory.latest_insider_trades_summaries), 1)
        self.assertEqual(memory.latest_insider_trades_summaries[0]["title"], "Insider filing event")
        self.assertGreaterEqual(len(memory.latest_decision_supporting_news), 1)
        self.assertEqual(updated[self.company.ticker]["last_decision_type"], "buy")


class CompanyAnalysisSummaryTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.user = user_model.objects.create_user(username="analysis-user", password="secret-pass-123")
        self.company = Company.objects.create(
            ticker="ANL",
            name="Analysis Company",
            sector="Technology",
            market="Nasdaq Stockholm",
            country="Sweden",
        )

    def _create_seed_evidence(self):
        CompanyIntelligenceItem.objects.create(
            company=self.company,
            category=CompanyIntelligenceItem.CATEGORY_NEWS,
            title="Old company news",
            url="https://example.com/analysis-old-news",
            source="Example News",
            item_date=date(2026, 4, 8),
        )
        CompanyIntelligenceItem.objects.create(
            company=self.company,
            category=CompanyIntelligenceItem.CATEGORY_REPORTS,
            title="Old quarterly filing",
            url="https://example.com/analysis-old-report",
            source="SEC",
            item_date=date(2026, 4, 8),
        )
        CompanyIntelligenceItem.objects.create(
            company=self.company,
            category=CompanyIntelligenceItem.CATEGORY_INSIDER,
            title="Insider buy filing",
            url="https://example.com/analysis-old-insider",
            source="FI",
            item_date=date(2026, 4, 8),
        )
        GlobalIntelligenceItem.objects.create(
            category=GlobalIntelligenceItem.CATEGORY_MARKET,
            title="Market context headline",
            url="https://example.com/analysis-old-macro",
            source="Reuters",
            summary="Market context",
            impact_summary="Risk appetite improved",
            item_date=date(2026, 4, 8),
        )

    def _initial_llm_payload(self):
        return {
            "baseline_memo": {
                "company_overview": "ANL builds analytics software.",
                "business_model": "Recurring subscriptions with enterprise contracts.",
                "business_keywords": ["analytics", "software"],
                "geography_keywords": ["US"],
                "risk_keywords": ["execution"],
                "what_usually_moves_the_stock": ["Earnings", "Product launches"],
                "key_risk_reward_drivers": ["Demand growth", "Execution risk"],
                "sector_sensitivity": "Sensitive to software spending cycles.",
                "investment_profile": {
                    "company_type": "small_cap_software",
                    "size_bucket": "small_cap",
                    "style": "growth",
                    "sector_theme": ["software"],
                    "cyclicality": "medium",
                    "risk_profile": "execution and demand risk",
                },
                "cutoff_date": "2026-04-10",
            },
            "recent_company_events": [
                {
                    "date": "2026-04-08",
                    "title": "Old company news",
                    "type": "news",
                    "why_it_matters": "Signals product demand.",
                    "direction": "positive",
                    "horizon_relevance_5_20d": "medium",
                }
            ],
            "recent_macro_events": [
                {
                    "date": "2026-04-08",
                    "title": "Market context headline",
                    "type": "macro",
                    "why_it_matters": "Risk sentiment supports growth assets.",
                    "direction": "mixed",
                    "horizon_relevance_5_20d": "medium",
                }
            ],
            "causal_analysis": [
                {
                    "window_start": "2026-04-07",
                    "window_end": "2026-04-08",
                    "what_happened": "Price moved sharply.",
                    "why_it_likely_happened": "News and sentiment aligned.",
                    "supporting_evidence": ["Old company news"],
                    "confidence": "medium",
                }
            ],
            "rolling_thesis": {
                "summary": "Thesis is constructive after recent updates.",
                "state": "strengthening",
                "new_catalysts": ["Demand momentum"],
                "new_risks": ["Competitive intensity"],
                "most_relevant_evidence": ["Old company news"],
                "cutoff_date": "2026-04-10",
            },
        }

    def _incremental_llm_payload(self):
        return {
            "previous_cutoff_date": "2026-04-10",
            "new_cutoff_date": "2026-04-12",
            "rolling_thesis": {
                "summary": "Thesis improved after new filing.",
                "state": "strengthening",
                "what_changed": ["New filing improved confidence."],
                "new_catalysts": ["Better margin visibility"],
                "new_risks": ["Macro demand uncertainty"],
                "most_relevant_evidence": [
                    {
                        "date": "2026-04-12",
                        "title": "New filing event",
                        "type": "filing",
                        "why_it_matters": "Improved growth outlook.",
                        "direction": "positive",
                        "horizon_relevance_5_20d": "high",
                    }
                ],
            },
            "causal_analysis_additions": [
                {
                    "window_start": "2026-04-11",
                    "window_end": "2026-04-12",
                    "what_happened": "Price rose after filing.",
                    "why_it_likely_happened": "Filing changed expectations.",
                    "supporting_evidence": ["New filing event"],
                    "confidence": "high",
                }
            ],
        }

    def test_company_analysis_schemas_disallow_additional_object_properties(self):
        def assert_closed_object_schemas(schema, path):
            if not isinstance(schema, dict):
                return
            if schema.get("type") == "object":
                self.assertIn(
                    "additionalProperties",
                    schema,
                    f"{path} is missing additionalProperties in strict schema mode.",
                )
                self.assertIs(
                    schema.get("additionalProperties"),
                    False,
                    f"{path} must set additionalProperties to False in strict schema mode.",
                )
                properties = schema.get("properties")
                if isinstance(properties, dict):
                    self.assertIn(
                        "required",
                        schema,
                        f"{path} is missing required in strict schema mode.",
                    )
                    required = schema.get("required")
                    self.assertIsInstance(
                        required,
                        list,
                        f"{path}.required must be a list in strict schema mode.",
                    )
                    self.assertEqual(
                        set(required),
                        set(properties.keys()),
                        f"{path}.required must include every key in properties in strict schema mode.",
                    )
            properties = schema.get("properties")
            if isinstance(properties, dict):
                for key, value in properties.items():
                    assert_closed_object_schemas(value, f"{path}.properties.{key}")
            items = schema.get("items")
            if isinstance(items, dict):
                assert_closed_object_schemas(items, f"{path}.items")
            for key in ("allOf", "anyOf", "oneOf"):
                variants = schema.get(key)
                if isinstance(variants, list):
                    for idx, variant in enumerate(variants):
                        assert_closed_object_schemas(variant, f"{path}.{key}[{idx}]")

        assert_closed_object_schemas(company_analysis_service.INITIAL_ANALYSIS_SCHEMA, "INITIAL_ANALYSIS_SCHEMA")
        assert_closed_object_schemas(company_analysis_service.INCREMENTAL_ANALYSIS_SCHEMA, "INCREMENTAL_ANALYSIS_SCHEMA")

    def test_company_analysis_context_events_include_direction_and_horizon_relevance(self):
        self._create_seed_evidence()

        context = company_analysis_service.get_company_analysis_context(self.company, "USD")

        self.assertTrue(context["company_events"])
        event = context["company_events"][0]
        self.assertIn(event.get("direction"), {"positive", "negative", "mixed", "neutral", "uncertain"})
        self.assertIn(event.get("horizon_relevance_5_20d"), {"high", "medium", "low", "uncertain"})

    def test_company_analysis_context_reuses_stored_report_summary_for_filing_events(self):
        self._create_seed_evidence()
        filing = CompanyIntelligenceItem.objects.filter(
            company=self.company,
            category=CompanyIntelligenceItem.CATEGORY_REPORTS,
        ).first()
        filing.report_summary = {
            "summary": "Margin visibility improved after the filing.",
            "period": "Q1 2026",
            "revenue": "",
            "revenue_growth": "Revenue grew.",
            "gross_margin": "",
            "ebit": "",
            "ebit_margin": "Margin expanded.",
            "net_income": "",
            "eps": "",
            "cash": "",
            "debt": "",
            "free_cash_flow": "",
            "guidance": "Guidance unchanged.",
            "capex": "",
            "order_backlog": "",
            "customer_concentration": "",
            "management_tone": "constructive",
            "red_flags": [],
            "why_it_matters_5_20d": ["Guidance support matters near term."],
            "why_it_matters_long_term": [],
            "special_situations": [],
        }
        filing.report_summary_generated_at = timezone.now()
        filing.save(update_fields=["report_summary", "report_summary_generated_at", "updated_at"])

        context = company_analysis_service.get_company_analysis_context(self.company, "USD")

        filing_event = next(row for row in context["company_events"] if row["type"] == "filing")
        self.assertIn("Margin visibility improved", filing_event["why_it_matters"])
        self.assertIn("Guidance support matters near term.", filing_event["why_it_matters"])

    @patch("ai_chat.services.stock_overview_ai._run_structured_llm")
    def test_first_analysis_creates_summary_and_version(self, run_structured_llm_mock):
        self._create_seed_evidence()
        llm_payload = self._initial_llm_payload()
        run_structured_llm_mock.return_value = {
            "raw_response": "raw-json",
            "parsed_payload": llm_payload,
            "model": "gpt-test",
            "latency_ms": 111,
        }

        summary = company_analysis_service.ensure_company_analysis_summary(self.company, "USD")

        self.assertIsNotNone(summary.pk)
        self.assertEqual(summary.baseline_cutoff_date.isoformat(), "2026-04-10")
        self.assertEqual(summary.rolling_cutoff_date.isoformat(), "2026-04-10")
        self.assertTrue(summary.baseline_company_overview)
        self.assertTrue(summary.rolling_thesis_summary)
        self.assertEqual(summary.summary_version, 1)
        self.assertEqual(CompanyAnalysisSummary.objects.count(), 1)
        self.assertEqual(CompanyAnalysisSummaryVersion.objects.count(), 1)
        version = CompanyAnalysisSummaryVersion.objects.get(summary=summary)
        self.assertEqual(version.version_kind, CompanyAnalysisSummaryVersion.KIND_INITIAL_BASELINE)
        self.assertEqual(version.cutoff_end_date.isoformat(), "2026-04-10")

    @patch("ai_chat.services.stock_overview_ai._run_structured_llm")
    def test_subsequent_analysis_with_no_new_evidence_reuses_summary(self, run_structured_llm_mock):
        self._create_seed_evidence()
        run_structured_llm_mock.return_value = {
            "raw_response": "raw-json",
            "parsed_payload": self._initial_llm_payload(),
            "model": "gpt-test",
            "latency_ms": 111,
        }
        summary = company_analysis_service.ensure_company_analysis_summary(self.company, "USD")
        self.assertEqual(summary.summary_version, 1)
        self.assertEqual(CompanyAnalysisSummaryVersion.objects.filter(summary=summary).count(), 1)
        run_structured_llm_mock.reset_mock()

        reused = company_analysis_service.ensure_company_analysis_summary(self.company, "USD")

        self.assertEqual(reused.summary_version, 1)
        self.assertEqual(CompanyAnalysisSummaryVersion.objects.filter(summary=summary).count(), 1)
        run_structured_llm_mock.assert_not_called()

    @patch("ai_chat.services.stock_overview_ai._run_structured_llm")
    def test_subsequent_analysis_with_new_evidence_updates_from_post_cutoff_only(self, run_structured_llm_mock):
        self._create_seed_evidence()
        run_structured_llm_mock.return_value = {
            "raw_response": "raw-json",
            "parsed_payload": self._initial_llm_payload(),
            "model": "gpt-test",
            "latency_ms": 111,
        }
        summary = company_analysis_service.ensure_company_analysis_summary(self.company, "USD")
        self.assertEqual(summary.summary_version, 1)

        CompanyIntelligenceItem.objects.create(
            company=self.company,
            category=CompanyIntelligenceItem.CATEGORY_REPORTS,
            title="New filing event",
            url="https://example.com/analysis-new-report",
            source="SEC",
            item_date=date(2026, 4, 12),
        )
        incremental_context = company_analysis_service.get_company_analysis_context(
            self.company,
            "USD",
            since_date=date(2026, 4, 10),
        )
        incremental_titles = [row["title"] for row in incremental_context["company_events"]]
        self.assertIn("New filing event", incremental_titles)
        self.assertNotIn("Old quarterly filing", incremental_titles)

        run_structured_llm_mock.reset_mock()
        run_structured_llm_mock.return_value = {
            "raw_response": "raw-json-update",
            "parsed_payload": self._incremental_llm_payload(),
            "model": "gpt-test",
            "latency_ms": 98,
        }

        updated = company_analysis_service.ensure_company_analysis_summary(self.company, "USD")

        self.assertEqual(updated.summary_version, 2)
        self.assertEqual(updated.rolling_cutoff_date.isoformat(), "2026-04-12")
        self.assertIn("Thesis improved", updated.rolling_thesis_summary)
        self.assertIn("New filing improved confidence.", updated.rolling_what_changed)
        self.assertIn("Better margin visibility", updated.rolling_new_catalysts)
        self.assertIn("Macro demand uncertainty", updated.rolling_new_risks)
        self.assertTrue(updated.rolling_most_relevant_evidence)
        self.assertEqual(CompanyAnalysisSummaryVersion.objects.filter(summary=updated).count(), 2)
        call_kwargs = run_structured_llm_mock.call_args.kwargs
        self.assertIn("New filing event", call_kwargs["user_prompt"])

    @patch("ai_chat.services.stock_overview_ai._run_structured_llm")
    def test_serialize_company_analysis_summary_returns_stable_payload(self, run_structured_llm_mock):
        self._create_seed_evidence()
        run_structured_llm_mock.return_value = {
            "raw_response": "raw-json",
            "parsed_payload": self._initial_llm_payload(),
            "model": "gpt-test",
            "latency_ms": 111,
        }
        summary = company_analysis_service.ensure_company_analysis_summary(self.company, "USD")

        serialized = company_analysis_service.serialize_company_analysis_summary(summary)

        self.assertEqual(serialized["ticker"], "ANL")
        self.assertEqual(serialized["summary_version"], 1)
        self.assertEqual(serialized["baseline"]["cutoff_date"], "2026-04-10")
        self.assertEqual(serialized["rolling"]["cutoff_date"], "2026-04-10")
        self.assertIn("what_changed", serialized["rolling"])
        self.assertIn("new_catalysts", serialized["rolling"])
        self.assertIn("new_risks", serialized["rolling"])
        self.assertIn("most_relevant_evidence", serialized["rolling"])
        self.assertIsInstance(serialized["rolling"]["latest_material_company_events"], list)
        self.assertTrue(serialized["updated_at"])

    @patch("ai_chat.services.prediction_ai.context.fetch_recent_watchlist_additions")
    @patch("ai_chat.services.prediction_ai.context.load_scenario_memories_for_prediction")
    @patch("ai_chat.services.prediction_ai.context.load_company_summaries_for_prediction")
    @patch("ai_chat.services.prediction_ai.context.fetch_stock_memory_snapshot")
    @patch("ai_chat.services.prediction_ai.context.fetch_portfolio_snapshot")
    @patch("ai_chat.services.prediction_ai.context.fetch_watchlist_snapshot")
    def test_prediction_context_uses_compact_stock_packets(
        self,
        fetch_watchlist_snapshot_mock,
        fetch_portfolio_snapshot_mock,
        fetch_stock_memory_snapshot_mock,
        load_company_summaries_mock,
        load_scenario_memories_mock,
        fetch_recent_watchlist_additions_mock,
    ):
        fetch_watchlist_snapshot_mock.return_value = {
            "generated_at": "2026-04-16T12:00:00+00:00",
            "stocks": [
                {
                    "company": {"ticker": "ANL"},
                    "latest_price": "50.00",
                    "performance": {"1d": "-2.0", "1w": "1.0", "1m": "4.0", "3m": "8.0"},
                    "valuation": {"forward_pe": "18.0"},
                    "risk": {"beta": "1.1"},
                    "recent_intelligence": {"news": [], "reports": [], "insider": []},
                }
            ],
        }
        fetch_portfolio_snapshot_mock.return_value = {
            "portfolio": {"available_cash": "1000.00", "total_equity": "1000.00", "currency": "USD", "holdings": []},
            "recent_transactions": [],
        }
        fetch_stock_memory_snapshot_mock.return_value = {"ANL": {"last_decision_type": "hold"}}
        fetch_recent_watchlist_additions_mock.return_value = []
        load_scenario_memories_mock.return_value = {"ANL": {"base_case": {"summary": "Base case."}}}
        load_company_summaries_mock.return_value = {
            "ANL": {
                "ticker": "ANL",
                "summary_version": 4,
                "baseline": {
                    "company_overview": "Analysis Company builds analytics software.",
                    "business_model": "Subscription software.",
                    "what_usually_moves_the_stock": ["earnings growth"],
                    "key_risk_reward_drivers": ["renewal risk"],
                    "sector_sensitivity": "Sensitive to software multiples.",
                },
                "rolling": {
                    "thesis_state": "stable",
                    "thesis_summary": "Stable thesis.",
                    "latest_material_company_events": [],
                    "latest_material_macro_events": [],
                    "latest_causal_analysis": [],
                },
            }
        }

        context = assistant_service._build_home_prediction_context(self.user, [self.company], "USD")

        fetch_watchlist_snapshot_mock.assert_called_once_with([self.company], "USD", fast_mode=False, force_refresh=True)
        load_company_summaries_mock.assert_called_once_with([self.company], "USD", check_latest_news=True)
        self.assertEqual(context["portfolio"]["available_cash"], "1000.00")
        self.assertEqual(context["stocks"][0]["ticker"], "ANL")
        self.assertEqual(context["stocks"][0]["static_overview"]["what_company_does"], "Analysis Company builds analytics software.")
        self.assertEqual(context["stocks"][0]["scenario_memory"]["base_case"]["summary"], "Base case.")
        self.assertEqual(context["stocks"][0]["rolling_thesis"]["state"], "stable")

    @patch("ai_chat.services.stock_overview_ai.fetch_company_intelligence", return_value={})
    @patch("ai_chat.services.stock_overview_ai._run_structured_llm", side_effect=OpenAIChatError("down"))
    def test_first_build_raises_and_does_not_save_summary_when_llm_unavailable(
        self,
        _run_structured_llm_mock,
        _fetch_company_intelligence_mock,
    ):
        with self.assertRaises(OpenAIChatError) as raised:
            company_analysis_service.ensure_company_analysis_summary(self.company, "USD")

        self.assertIn("Company analysis failed for ANL", str(raised.exception))
        self.assertEqual(CompanyAnalysisSummary.objects.filter(company=self.company).count(), 0)
        self.assertEqual(CompanyAnalysisSummaryVersion.objects.count(), 0)

    @patch("ai_chat.services.stock_overview_ai._run_structured_llm")
    def test_incremental_update_raises_and_preserves_existing_summary_when_llm_fails(self, run_structured_llm_mock):
        self._create_seed_evidence()
        run_structured_llm_mock.return_value = {
            "raw_response": "raw-json",
            "parsed_payload": self._initial_llm_payload(),
            "model": "gpt-test",
            "latency_ms": 111,
        }
        summary = company_analysis_service.ensure_company_analysis_summary(self.company, "USD")
        initial_version = summary.summary_version
        initial_rolling = summary.rolling_thesis_summary
        run_structured_llm_mock.reset_mock()

        CompanyIntelligenceItem.objects.create(
            company=self.company,
            category=CompanyIntelligenceItem.CATEGORY_NEWS,
            title="Post-cutoff update event",
            url="https://example.com/analysis-post-cutoff",
            source="Example News",
            item_date=date(2026, 4, 12),
        )
        run_structured_llm_mock.side_effect = OpenAIChatError("down")

        with self.assertRaises(OpenAIChatError) as raised:
            company_analysis_service.ensure_company_analysis_summary(self.company, "USD")

        self.assertIn("Company analysis failed for ANL", str(raised.exception))
        summary.refresh_from_db()
        self.assertEqual(summary.summary_version, initial_version)
        self.assertEqual(summary.rolling_thesis_summary, initial_rolling)
        self.assertEqual(CompanyAnalysisSummaryVersion.objects.filter(summary=summary).count(), 1)

    @patch("ai_chat.services.stock_overview_ai.fetch_company_intelligence", return_value={})
    def test_context_backfills_missing_item_dates(self, _fetch_company_intelligence_mock):
        CompanyIntelligenceItem.objects.create(
            company=self.company,
            category=CompanyIntelligenceItem.CATEGORY_NEWS,
            title="Date-missing item",
            url="https://example.com/date-missing",
            source="Example News",
            item_date=None,
            first_seen_at=timezone.now() - timedelta(days=3),
        )

        context = company_analysis_service.get_company_analysis_context(self.company, "USD")

        self.assertTrue(context["company_events"])
        self.assertTrue(context["company_events"][0].get("date"))

    @patch("ai_chat.services.stock_overview_ai._run_structured_llm")
    def test_prediction_summary_accessor_reuses_existing_without_incremental_refresh(self, run_structured_llm_mock):
        self._create_seed_evidence()
        run_structured_llm_mock.return_value = {
            "raw_response": "raw-json",
            "parsed_payload": self._initial_llm_payload(),
            "model": "gpt-test",
            "latency_ms": 111,
        }
        summary = company_analysis_service.ensure_company_analysis_summary(self.company, "USD")
        run_structured_llm_mock.reset_mock()

        reused = company_analysis_service.get_company_analysis_summary_for_prediction(self.company, "USD")

        self.assertEqual(reused.pk, summary.pk)
        run_structured_llm_mock.assert_not_called()

    @patch("ai_chat.services.stock_overview_ai.fetch_company_intelligence", return_value={})
    @patch("ai_chat.services.stock_overview_ai._run_structured_llm")
    def test_prediction_summary_accessor_raises_when_missing(
        self,
        run_structured_llm_mock,
        _fetch_company_intelligence_mock,
    ):
        with self.assertRaises(OpenAIChatError) as raised:
            company_analysis_service.get_company_analysis_summary_for_prediction(self.company, "USD")

        self.assertIn("no stored company overview exists", str(raised.exception))
        run_structured_llm_mock.assert_not_called()


class CompanyScenarioSummaryTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(
            ticker="ANL",
            name="Analytics Ltd",
            sector="Software",
            market="NASDAQ",
            country="US",
        )
        CompanyIntelligenceItem.objects.create(
            company=self.company,
            category=CompanyIntelligenceItem.CATEGORY_NEWS,
            title="Analytics Ltd wins new customer",
            url="https://example.com/anl-news",
            source="Company website",
            item_date=date(2026, 4, 20),
            ai_summary="Analytics won a new customer.",
            ai_why_it_matters="New customer demand supports the growth case.",
            ai_direction="positive",
            ai_horizon_relevance="medium",
            ai_summary_generated_at=timezone.now(),
        )

    @patch("ai_chat.services.stock_scenario_ai.context.build_stock_ai_context")
    @patch("ai_chat.services.stock_scenario_ai.service.openai_chat_completion")
    def test_stock_scenario_ai_persists_bull_base_bear_memory(self, openai_mock, stock_context_mock):
        stock_context_mock.return_value = {
            "latest_price": "10.00",
            "performance": {"1m": "5.00"},
            "valuation": {"forward_pe": "20.00"},
            "risk": {"summary": "medium"},
        }
        openai_mock.return_value = {
            "answer": json.dumps(
                {
                    "bull_case": {
                        "summary": "Growth accelerates.",
                        "drivers": ["Customer wins", "Margin expansion"],
                        "valuation_view": "Premium multiple is justified if growth improves.",
                    },
                    "base_case": {
                        "summary": "Growth remains steady.",
                        "drivers": ["Existing demand"],
                        "valuation_view": "Current valuation is fair.",
                    },
                    "bear_case": {
                        "summary": "Growth slows.",
                        "drivers": ["Execution risk"],
                        "valuation_view": "Multiple compresses if demand weakens.",
                    },
                    "key_variables": ["revenue growth", "EBIT margin"],
                    "watch_triggers": ["new customer wins", "margin warning"],
                }
            ),
            "model": "gpt-test",
        }

        summary = ensure_company_scenario_summary(self.company, "USD")

        self.assertEqual(CompanyScenarioSummary.objects.count(), 1)
        self.assertEqual(summary.bull_case["summary"], "Growth accelerates.")
        self.assertEqual(summary.key_variables[0], "revenue growth")


class HomePredictionModuleRegressionTests(TestCase):
    def _build_minimal_context(self):
        return {
            "portfolio": {
                "available_cash": "1000.00",
                "total_equity": "1000.00",
                "holdings": [],
            },
            "watchlist_universe": [
                {
                    "company": {"ticker": "SVC", "sector": "Tech"},
                    "latest_price": "123.45",
                    "performance": {"1w": "1.0", "1m": "3.0", "3m": "8.0"},
                    "valuation": {"forward_pe": "18.0"},
                    "risk": {"beta": "1.2"},
                    "recent_intelligence": {"news": [], "reports": [], "insider": []},
                }
            ],
            "stock_memory_by_ticker": {},
            "decision_evidence_by_ticker": {},
            "recent_watchlist_additions": [],
            "policy": {"holding_horizon_days": {"min": 5, "max": 20}},
        }

    def test_normalize_key_factors_uses_fallback_when_llm_factors_are_empty(self):
        normalized = _normalize_key_factors(
            [],
            fallback=[
                "NVDA: 2026-04-10 filing raised guidance (positive, high relevance)",
                "EVO: 2026-04-09 launch update supports near-term demand (positive, medium relevance)",
            ],
        )

        self.assertEqual(len(normalized), 2)
        self.assertIn("NVDA:", normalized[0])
        self.assertIn("EVO:", normalized[1])

    def test_constraint_state_reserve_policy_uses_cash_or_equity_floor(self):
        context = self._build_minimal_context()
        context["portfolio"]["available_cash"] = "1000.00"
        context["portfolio"]["total_equity"] = "10000.00"

        state = build_constraint_state(context)

        self.assertEqual(state["reserve_cash"], Decimal("500.00"))
        self.assertEqual(state["investable_cash"], Decimal("500.00"))

    def test_enforced_plan_rejects_invalid_llm_buy_ticker(self):
        state = build_constraint_state(self._build_minimal_context())
        llm_payload = {
            "summary": "Try buy outside universe",
            "recommendation": {
                "title": "Buy unknown",
                "action_type": "buy",
                "actions": [{"ticker": "XXXX", "action": "buy"}],
            },
        }

        plan = enforce_llm_recommendation(llm_payload, state)

        self.assertEqual(plan["action_type"], "no_action")
        self.assertEqual(plan["actions"][0]["ticker"], "CASH")

    def test_enforced_plan_buy_sizes_whole_shares(self):
        state = build_constraint_state(self._build_minimal_context())
        llm_payload = {
            "summary": "Buy SVC",
            "recommendation": {
                "title": "Add SVC",
                "action_type": "buy",
                "actions": [{"ticker": "SVC", "action": "buy"}],
            },
        }

        plan = enforce_llm_recommendation(llm_payload, state)

        self.assertEqual(plan["action_type"], "buy")
        self.assertEqual(plan["actions"][0]["ticker"], "SVC")
        self.assertEqual(plan["actions"][0]["quantity"], "2")

    def test_rendered_payload_preserves_enforced_actions_and_compact_llm_fields(self):
        enforced_plan = {
            "summary": "Portfolio concentration is low.",
            "title": "Add SVC",
            "action_type": "buy",
            "actions": [{"ticker": "SVC", "action": "buy", "quantity": "7"}],
            "action_summary": "Buy 7 SVC",
            "reason": "buy",
            "holding_horizon_note": "This recommendation is optimized for a 5-20 day swing-trade holding window.",
            "cash": {
                "available_now": "1000.00",
                "sell_proceeds": "0.00",
                "buy_spend": "864.15",
                "projected_cash_end": "135.85",
                "reserve_cash": "100.00",
            },
        }
        llm_payload = json.loads(
            json.dumps(
                {
                    "recommendation": {
                        "action_type": "buy",
                        "actions": [{"ticker": "SVC", "action": "buy"}],
                        "summary": "Buy setup is stronger than staying in cash.",
                        "why_this_action": "Fresh evidence supports adding SVC.",
                        "why_not_the_alternatives": "Holding cash has weaker expected upside.",
                        "key_evidence": ["SVC has the clearest setup in the current context."],
                        "main_risk": "Risk",
                        "what_would_change_my_view": ["Change"],
                    },
                    "new_prediction_thesis": {
                        "state": "buy",
                        "summary": "SVC is the active buy candidate.",
                        "portfolio_watch_triggers": ["SVC setup weakens"],
                    },
                    "per_stock_thesis_updates": [
                        {
                            "ticker": "SVC",
                            "state": "improving",
                            "summary": "Setup improved.",
                            "watch_triggers": ["momentum fades"],
                        }
                    ],
                }
            )
        )

        payload = build_prediction_payload(enforced_plan=enforced_plan, llm_payload=llm_payload)

        self.assertEqual(payload["recommendation"]["actions"][0]["ticker"], "SVC")
        self.assertEqual(payload["recommendation"]["actions"][0]["quantity"], "7")
        self.assertEqual(payload["recommendation"]["key_evidence"][0], "SVC has the clearest setup in the current context.")
        self.assertEqual(payload["new_prediction_thesis"]["state"], "buy")
