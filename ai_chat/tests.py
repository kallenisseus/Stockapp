import json
from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from ai_chat.models import CompanyAnalysisSummary, CompanyAnalysisSummaryVersion
import ai_chat.services.assistant as assistant_service
import ai_chat.services.company_analysis as company_analysis_service
from ai_chat.services.assistant import (
    build_home_ai_answer,
    build_home_prediction_answer,
    build_stock_ai_answer,
)
from ai_chat.services.openai_client import OpenAIChatError
from ai_chat.services.stock_memory import (
    ensure_stock_memory_for_company,
    update_stock_memory_from_prediction,
)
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

    @patch("ai_chat.services.assistant._call_llm_with_context", side_effect=OpenAIChatError("down"))
    @patch("ai_chat.services.assistant._build_precise_home_prediction_plan")
    @patch("ai_chat.services.assistant._build_home_prediction_context")
    def test_home_prediction_returns_engine_plan_when_llm_fails(
        self,
        build_context_mock,
        build_plan_mock,
        _llm_call_mock,
    ):
        build_context_mock.return_value = {
            "portfolio": {},
            "watchlist_universe": [],
            "aggregate": {},
            "recent_transactions": [],
        }
        build_plan_mock.return_value = {
            "summary": "Portfolio is balanced for now.",
            "recommendation": {
                "title": "Hold current positions",
                "action_type": "hold",
                "actions": [{"ticker": "SVC", "action": "hold", "quantity": "1.000000"}],
                "action_summary": "Hold 1.000000 SVC",
                "why_this_is_good": "No stronger signal yet.",
                "portfolio_logic": "Preserves balance and cash flexibility.",
                "why_now": "No immediate catalyst to rotate.",
                "main_risk": "Missed upside in alternatives.",
                "what_would_change_my_view": "Clear momentum + valuation divergence.",
                "confidence": "Medium",
            },
            "actions": {"ranked": []},
        }

        payload = build_home_prediction_answer(self.user, [self.company], "USD", history=[])

        self.assertEqual(payload["mode"], "engine")
        self.assertIn("Hold current positions", payload["answer"])
        self.assertIn("prediction", payload)
        self.assertEqual(payload["prediction"]["recommendation"]["action_type"], "hold")
        self.assertNotIn("llm_error", payload)

    @patch("ai_chat.services.assistant._call_llm_with_context", side_effect=OpenAIChatError("down"))
    @patch("ai_chat.services.assistant._build_precise_home_prediction_plan")
    @patch("ai_chat.services.assistant._build_home_prediction_context")
    def test_home_prediction_engine_payload_applies_hold_contract_and_action_dedup(
        self,
        build_context_mock,
        build_plan_mock,
        _llm_call_mock,
    ):
        build_context_mock.return_value = {
            "portfolio": {},
            "watchlist_universe": [],
            "aggregate": {},
            "recent_transactions": [],
        }
        build_plan_mock.return_value = {
            "summary": "Portfolio remains stable.",
            "recommendation": {
                "title": "Hold current positions",
                "action_type": "hold",
                "actions": [
                    {"ticker": "SVC", "action": "hold", "quantity": "1.000000"},
                    {"ticker": "SVC", "action": "hold", "quantity": "1.000000"},
                ],
                "why_this_is_good": "Current setup uses recent intelligence and directly addresses no stronger move today.",
                "portfolio_logic": "Decision uses relative opportunity score from the planner.",
                "why_now": "Current momentum, valuation, and recent intelligence support acting now rather than delaying.",
            },
            "actions": {"ranked": []},
        }

        payload = build_home_prediction_answer(self.user, [self.company], "USD", history=[])

        recommendation = payload["prediction"]["recommendation"]
        self.assertEqual(payload["mode"], "engine")
        self.assertEqual(recommendation["action_type"], "hold")
        self.assertEqual(len(recommendation["actions"]), 1)
        self.assertEqual(recommendation["actions"][0]["quantity"], "1")
        self.assertIn("buying, trimming, or selling", recommendation["why_now"].lower())
        self.assertIn("swing-trade", recommendation["holding_horizon_note"].lower())
        self.assertNotIn("recent intelligence", recommendation["why_this_is_good"].lower())
        self.assertNotIn("relative opportunity score", recommendation["portfolio_logic"].lower())
        self.assertGreaterEqual(len(recommendation["key_factors_used"]), 1)
        self.assertTrue(recommendation["alternative_comparison"])

    @patch("ai_chat.services.assistant._call_llm_with_context", side_effect=OpenAIChatError("down"))
    @patch("ai_chat.services.assistant._build_precise_home_prediction_plan")
    @patch("ai_chat.services.assistant._build_home_prediction_context")
    def test_home_prediction_engine_payload_rounds_action_quantities_to_whole_shares(
        self,
        build_context_mock,
        build_plan_mock,
        _llm_call_mock,
    ):
        build_context_mock.return_value = {
            "portfolio": {},
            "watchlist_universe": [],
            "aggregate": {},
            "recent_transactions": [],
        }
        build_plan_mock.return_value = {
            "summary": "Portfolio has room for one higher-risk add.",
            "recommendation": {
                "title": "Add TOBII",
                "action_type": "buy",
                "actions": [{"ticker": "TOBII", "action": "buy", "quantity": "913.677725"}],
                "action_summary": "Buy TOBII 913.677725",
                "why_this_is_good": "Diversification improves.",
                "portfolio_logic": "Keeps concentration under control.",
                "why_now": "Risk/reward setup is favorable versus holding cash.",
                "main_risk": "Trend can reverse.",
                "what_would_change_my_view": "A weaker momentum profile.",
                "confidence": "Low",
                "new_stocks_review": "Newly added stocks reviewed: TOBII looks watch-worthy but not strongest today.",
            },
            "actions": {"ranked": []},
        }

        payload = build_home_prediction_answer(self.user, [self.company], "USD", history=[])

        recommendation = payload["prediction"]["recommendation"]
        self.assertEqual(payload["mode"], "engine")
        self.assertEqual(recommendation["actions"][0]["quantity"], "913")
        self.assertIn("swing-trade", recommendation["holding_horizon_note"].lower())
        self.assertEqual(
            recommendation["new_stocks_review"],
            "Newly added stocks reviewed: TOBII looks watch-worthy but not strongest today.",
        )

    @patch("ai_chat.services.assistant._build_precise_home_prediction_plan")
    @patch("ai_chat.services.assistant.update_stock_memory_from_prediction")
    @patch("ai_chat.services.assistant._call_llm_with_context")
    @patch("ai_chat.services.assistant._build_home_prediction_context")
    def test_home_prediction_uses_llm_decision_then_backend_sizes_whole_shares(
        self,
        build_context_mock,
        llm_call_mock,
        update_memory_mock,
        build_plan_mock,
    ):
        build_context_mock.return_value = {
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
            "company_analysis_by_ticker": {},
            "recent_watchlist_additions": [],
            "policy": {"holding_horizon_days": {"min": 5, "max": 20}},
            "aggregate": {},
            "recent_transactions": [],
        }
        llm_call_mock.return_value = {
            "answer": json.dumps(
                {
                    "summary": "Buy setup is stronger than staying in cash.",
                    "recommendation": {
                        "title": "Add SVC",
                        "action_type": "buy",
                        "actions": [{"ticker": "SVC", "action": "buy"}],
                        "why_this_is_good": "Exposure improves portfolio quality.",
                        "key_factors_used": ["Momentum", "Valuation"],
                        "new_stocks_review": "",
                        "alternative_comparison": "Holding cash was considered.",
                        "holding_horizon_note": "",
                        "portfolio_logic": "Keeps risk constraints in range.",
                        "why_now": "Signals are favorable now.",
                        "main_risk": "Trend can reverse.",
                        "what_would_change_my_view": "A clear breakdown in setup.",
                        "confidence": "Medium",
                    },
                    "disclaimer": "This is ai generated, do your own research.",
                }
            ),
            "mode": "llm",
            "model": "gpt-test",
        }
        update_memory_mock.return_value = {}
        build_plan_mock.return_value = {"summary": "fallback"}

        payload = build_home_prediction_answer(self.user, [self.company], "USD", history=[])

        self.assertEqual(payload["mode"], "llm")
        recommendation = payload["prediction"]["recommendation"]
        self.assertEqual(recommendation["action_type"], "buy")
        self.assertEqual(recommendation["actions"][0]["ticker"], "SVC")
        self.assertEqual(recommendation["actions"][0]["quantity"], "2")
        self.assertTrue(any("SVC" in factor for factor in recommendation["key_factors_used"]))
        self.assertFalse(any("momentum" == factor.lower() for factor in recommendation["key_factors_used"]))
        build_plan_mock.assert_not_called()

    @patch("ai_chat.services.assistant._build_precise_home_prediction_plan")
    @patch("ai_chat.services.assistant.update_stock_memory_from_prediction")
    @patch("ai_chat.services.assistant._call_llm_with_context")
    @patch("ai_chat.services.assistant._build_home_prediction_context")
    def test_home_prediction_rejects_impossible_llm_action_and_returns_no_action(
        self,
        build_context_mock,
        llm_call_mock,
        update_memory_mock,
        build_plan_mock,
    ):
        build_context_mock.return_value = {
            "portfolio": {
                "available_cash": "20.00",
                "total_equity": "270.00",
                "holdings": [
                    {
                        "ticker": "SVC",
                        "quantity": "2.500000",
                        "current_price": "100.00",
                        "market_value": "250.00",
                        "unrealized_gain_loss_pct": "2.10",
                    }
                ],
            },
            "watchlist_universe": [
                {
                    "company": {"ticker": "SVC", "sector": "Tech"},
                    "latest_price": "100.00",
                    "performance": {"1w": "0.5", "1m": "1.0", "3m": "2.0"},
                    "valuation": {"forward_pe": "20.0"},
                    "risk": {"beta": "1.1"},
                    "recent_intelligence": {"news": [], "reports": [], "insider": []},
                }
            ],
            "stock_memory_by_ticker": {},
            "company_analysis_by_ticker": {},
            "recent_watchlist_additions": [],
            "policy": {"holding_horizon_days": {"min": 5, "max": 20}},
            "aggregate": {},
            "recent_transactions": [],
        }
        llm_call_mock.return_value = {
            "answer": json.dumps(
                {
                    "summary": "Try to buy a ticker outside the universe.",
                    "recommendation": {
                        "title": "Add unknown stock",
                        "action_type": "buy",
                        "actions": [{"ticker": "XXXX", "action": "buy"}],
                        "why_this_is_good": "Would be nice if possible.",
                        "key_factors_used": ["Diversification"],
                        "new_stocks_review": "",
                        "alternative_comparison": "Holding was considered.",
                        "holding_horizon_note": "",
                        "portfolio_logic": "N/A",
                        "why_now": "N/A",
                        "main_risk": "N/A",
                        "what_would_change_my_view": "N/A",
                        "confidence": "Low",
                    },
                    "disclaimer": "This is ai generated, do your own research.",
                }
            ),
            "mode": "llm",
            "model": "gpt-test",
        }
        update_memory_mock.return_value = {}
        build_plan_mock.return_value = {"summary": "fallback"}

        payload = build_home_prediction_answer(self.user, [self.company], "USD", history=[])

        recommendation = payload["prediction"]["recommendation"]
        self.assertEqual(payload["mode"], "llm")
        self.assertEqual(recommendation["action_type"], "no_action")
        self.assertEqual(recommendation["actions"][0]["ticker"], "CASH")
        self.assertEqual(recommendation["actions"][0]["quantity"], "0")
        build_plan_mock.assert_not_called()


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

    @patch("ai_chat.services.stock_memory.build_stock_ai_context")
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

    @patch("ai_chat.services.stock_memory.build_stock_ai_context")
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
                "what_usually_moves_the_stock": ["Earnings", "Product launches"],
                "key_risk_reward_drivers": ["Demand growth", "Execution risk"],
                "sector_sensitivity": "Sensitive to software spending cycles.",
                "cutoff_date": "2026-04-10",
            },
            "recent_company_events": [
                {
                    "date": "2026-04-08",
                    "title": "Old company news",
                    "type": "news",
                    "why_it_matters": "Signals product demand.",
                    "direction": "positive",
                }
            ],
            "recent_macro_events": [
                {
                    "date": "2026-04-08",
                    "title": "Market context headline",
                    "why_it_matters": "Risk sentiment supports growth assets.",
                    "direction": "mixed",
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

    def test_company_analysis_context_events_include_direction_and_horizon_relevance(self):
        self._create_seed_evidence()

        context = company_analysis_service.get_company_analysis_context(self.company, "USD")

        self.assertTrue(context["company_events"])
        event = context["company_events"][0]
        self.assertIn(event.get("direction"), {"positive", "negative", "mixed", "neutral", "uncertain"})
        self.assertIn(event.get("horizon_relevance_5_20d"), {"high", "medium", "low", "uncertain"})

    @patch("ai_chat.services.company_analysis._run_structured_llm")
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

    @patch("ai_chat.services.company_analysis._run_structured_llm")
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

    @patch("ai_chat.services.company_analysis._run_structured_llm")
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
        self.assertEqual(CompanyAnalysisSummaryVersion.objects.filter(summary=updated).count(), 2)
        call_kwargs = run_structured_llm_mock.call_args.kwargs
        self.assertIn("New filing event", call_kwargs["user_prompt"])

    @patch("ai_chat.services.company_analysis._run_structured_llm")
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
        self.assertIsInstance(serialized["rolling"]["latest_material_company_events"], list)
        self.assertTrue(serialized["updated_at"])

    @patch("ai_chat.services.assistant.ensure_stock_memory_for_watchlist")
    @patch("ai_chat.services.assistant.serialize_company_analysis_summary")
    @patch("ai_chat.services.assistant.ensure_company_analysis_summary")
    @patch("ai_chat.services.assistant.fetch_trade_transaction_page")
    @patch("ai_chat.services.assistant.build_portfolio_summary")
    @patch("ai_chat.services.assistant.build_home_ai_context")
    def test_prediction_context_includes_company_analysis_by_ticker(
        self,
        build_home_ai_context_mock,
        build_portfolio_summary_mock,
        fetch_trade_transaction_page_mock,
        ensure_company_analysis_summary_mock,
        serialize_company_analysis_summary_mock,
        ensure_stock_memory_for_watchlist_mock,
    ):
        build_home_ai_context_mock.return_value = {
            "generated_at": "2026-04-16T12:00:00+00:00",
            "stocks": [],
            "aggregate": {"stock_count": 1},
        }
        build_portfolio_summary_mock.return_value = {"available_cash": "1000.00"}
        fetch_trade_transaction_page_mock.return_value = {"items": []}
        ensure_company_analysis_summary_mock.return_value = object()
        serialize_company_analysis_summary_mock.return_value = {"ticker": "ANL", "summary_version": 4}
        ensure_stock_memory_for_watchlist_mock.return_value = {"ANL": {"ticker": "ANL"}}

        context = assistant_service._build_home_prediction_context(self.user, [self.company], "USD")

        self.assertIn("company_analysis_by_ticker", context)
        self.assertEqual(context["company_analysis_by_ticker"]["ANL"]["summary_version"], 4)
        self.assertIn("decision_evidence_by_ticker", context)
        self.assertEqual(context["decision_evidence_by_ticker"]["ANL"]["thesis_state"], "uncertain")
        self.assertIn("stock_memory_by_ticker", context)
        self.assertEqual(context["stock_memory_by_ticker"]["ANL"]["ticker"], "ANL")

    @patch("ai_chat.services.company_analysis._run_structured_llm", side_effect=OpenAIChatError("down"))
    def test_first_build_fallback_creates_minimal_summary_when_llm_unavailable(self, _run_structured_llm_mock):
        summary = company_analysis_service.ensure_company_analysis_summary(self.company, "USD")

        self.assertIsNotNone(summary.pk)
        self.assertEqual(summary.summary_version, 1)
        self.assertTrue(summary.baseline_company_overview)
        self.assertEqual(summary.model_name, "deterministic_fallback")
        self.assertEqual(CompanyAnalysisSummaryVersion.objects.filter(summary=summary).count(), 1)

    @patch("ai_chat.services.company_analysis._run_structured_llm")
    def test_incremental_update_preserves_previous_summary_when_llm_fails(self, run_structured_llm_mock):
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

        preserved = company_analysis_service.ensure_company_analysis_summary(self.company, "USD")

        self.assertEqual(preserved.summary_version, initial_version)
        self.assertEqual(preserved.rolling_thesis_summary, initial_rolling)
        self.assertEqual(CompanyAnalysisSummaryVersion.objects.filter(summary=summary).count(), 1)
