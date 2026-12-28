"""合成招聘文本，覆盖到岗筛选。只使用固定日期，不读取用户资料，不联网。"""

import json
import unittest
from datetime import date, datetime

import intern_period as ip

DAY = date(2026, 12, 27)
WINTER = date(2027, 1, 1), date(2027, 2, 28)
SUMMER = date(2027, 6, 1), date(2027, 8, 31)


def check(s, window=WINTER, **kwargs):
    return ip.match(s, *window, today=kwargs.pop("today", DAY), **kwargs)


def periods(s, **kwargs):
    ranges = ip.analyse(s, today=kwargs.pop("today", DAY), **kwargs)["ranges"]
    return [(r["start"], r["end"]) for r in ranges]


class StartDates(unittest.TestCase):
    def test_recruiting_now_for_summer(self):
        for title in (
            "【云杉证券】2027年暑期实习招聘",
            "暑假实习生",
            "2027 Summer Analyst",
            "Summer Internship 2027",
            "2027年夏季实习项目",
            "暑期项目",
        ):
            s = (
                title
                + "\n12月27日发布，申请时间为1月1日至1月25日。\n投研岗，硕士优先，每周3天。"
            )
            with self.subTest(title=title):
                self.assertEqual(check(s)["kind"], "summer")
                self.assertEqual(check(s)["status"], "miss")
                self.assertEqual(check(s, SUMMER)["status"], "match")
                self.assertNotIn("1月25日", check(s)["evidence"])

    def test_seasons_consistent_with_presets(self):
        cases = [
            ("【2027寒假实习】研究助理", "winter", ("2027-01-01", "2027-02-28")),
            ("2027春季见习项目", "spring", ("2027-03-01", "2027-05-31")),
            ("2027暑假研习岗，预计暑假到岗", "summer", ("2027-06-01", "2027-08-31")),
            ("2027秋季实习项目", "autumn", ("2027-09-01", "2027-11-30")),
            ("2028年寒假项目", "winter", ("2028-01-01", "2028-02-29")),
        ]
        for s, kind, dates in cases:
            with self.subTest(s=s):
                self.assertEqual(check(s)["kind"], kind)
                self.assertEqual(periods(s), [dates])

    def test_deadline_and_hiring_days_are_not_starts(self):
        for s in (
            "【1月上旬】金融实习岗位汇总",
            "12月20日发布，1月20日截止，2月1日笔试",
            "网申截止：2027年1月22日，需要可实习半年",
            "请于1月15日前投递，邮件中说明可到岗日",
            "申请时间为2027年1月至2月，岗位要求到岗每周五天",
            "投递日期：2027-01-15\n实习期间向各公司发放问卷",
            "实习生招聘时间：2027年1月1日至1月20日",
            "招聘时间 1.10-1.20，面试通过后到岗",
            "笔试时间：2027.1.15，面试时间1月下旬",
            "2027年1月面试决定到岗时间",
            "1月15日投递简历，到岗时间待定",
            "招聘直播，2027年1月宣讲",
            "实习截止到2027年1月20日",
            "可实习至2027年1月30日",
            "暑期实习招聘会将于1月召开",
            "寒假期间开放申请",
            "春招补录，秋招留用",
        ):
            with self.subTest(s=s):
                self.assertEqual(check(s)["status"], "check")
                self.assertFalse(periods(s))

    def test_graduation_template_and_duration_are_not_starts(self):
        for s in (
            "本科大三或研一，预计2029年6月毕业，实习3到6个月",
            "要求2028年8月至2029年7月期间毕业，能到岗至少6个月",
            "请在标题按姓名+毕业时间+到岗日期填写，例如2027年1月入职。",
            "标题示例：李某-2029届-2027.1.15到岗-6个月",
            "实习周期3~6个月，入职后每周至少4天",
            "实习期限半年，可实习3-6个月，领导希望人选尽早确定",
            "到岗6个月以上，不接受短期实习",
            "能保证每周到岗3-5天，至少实习六个月",
            "实习时间：每周四天，至少连续三个月",
            "能保证实习时间3-6月以上",
            "工作时间：每周一至周五 9:00–17:00",
            "有暑假实习经历优先",
            "曾参加暑期实习项目者优先",
            "非暑期实习生，日常招聘中",
            "不接受寒假短期实习，至少6个月",
            "不接受短期和寒假实习",
            "暑期短期实习不接受",
            "寒假实习生已停招，日常实习请投递",
            "可安排到岗，连续实习至少6个月，考勤上岗时记录",
        ):
            with self.subTest(s=s):
                self.assertEqual(check(s)["status"], "check")
                self.assertEqual(periods(s), [])

    def test_other_eligibility_does_not_change_date_match(self):
        s = "证券行研，硕士优先，需实习六个月以上，2027年1月中下旬入职，2028年6月以后毕业。"
        self.assertEqual(check(s)["status"], "match")
        self.assertEqual(periods(s), [("2027-01-11", "2027-01-31")])
        self.assertNotIn("硕士", check(s)["evidence"])

    def test_roles_requiring_season_experience_do_not_cancel_daily_role(self):
        s = "金融行业日常实习，暑期实习经历者优先。表现优秀可转为暑期实习生。"
        self.assertEqual(check(s)["kind"], "rolling")
        self.assertEqual(check(s, SUMMER)["status"], "check")

    def test_month_day_and_fullwidth(self):
        for s in (
            "预计一月十五日到岗",
            "到岗时间：2027年1月15日",
            "入职日期：2027/01/15",
            "20270115入职",
            "2027-01-15到岗",
            "２０２７．１．１５正式上岗",
            "二〇二七年一月十五号入职",
            "要求1/15可正式到岗",
            "【入职时间】\n2027 年 1 月 15 日",
            "实习开始日期: 2027.1.15",
            "2027年1月15日开始实习",
        ):
            with self.subTest(s=s):
                self.assertEqual(periods(s), [("2027-01-15", "2027-01-15")])
                self.assertEqual(check(s)["status"], "match")
                self.assertEqual(check(s, SUMMER)["status"], "miss")
                self.assertTrue(check(s)["evidence"])

    def test_month_parts_are_inclusive(self):
        for alias, a, b in (
            ("初", 1, 10),
            ("上旬", 1, 10),
            ("中旬", 11, 20),
            ("中下旬", 11, 31),
            ("上中旬", 1, 20),
            ("下旬", 21, 31),
            ("底", 21, 31),
            ("末", 21, 31),
            ("上半月", 1, 15),
            ("下半月", 16, 31),
        ):
            s = f"一月{alias}能到岗"
            with self.subTest(alias=alias):
                self.assertEqual(periods(s), [(f"2027-01-{a:02}", f"2027-01-{b:02}")])
        single = date(2027, 1, 11)
        self.assertEqual(check("1月中下旬入职", (single, single))["status"], "match")
        self.assertEqual(check("1月上旬入职", (single, single))["status"], "miss")

    def test_single_sided_limits(self):
        for s, a, b in (
            ("须1月15日前到岗", "", "2027-01-14"),
            ("最晚2月底到岗", "", "2027-02-28"),
            ("1月15日后入职", "2027-01-16", ""),
            ("6月1日起入职", "2027-06-01", ""),
            ("不得早于6月初入职", "2027-06-01", ""),
            ("最早入职时间1月15日", "2027-01-15", ""),
            ("最晚入职日期为1月25日", "", "2027-01-25"),
        ):
            with self.subTest(s=s):
                self.assertEqual(periods(s), [(a, b)])
        self.assertEqual(check("最早6月入职")["status"], "miss")
        self.assertEqual(check("最晚1月15日到岗", SUMMER)["status"], "miss")
        self.assertEqual(check("最早1月15日到岗", SUMMER)["status"], "check")
        self.assertEqual(check("最晚8月底入职")["status"], "check")

    def test_shorthand_ranges_and_two_cohorts(self):
        for s, ends in (
            ("1月初至中旬入职", ("2027-01-01", "2027-01-20")),
            ("1月中旬至下旬到岗", ("2027-01-11", "2027-01-31")),
            ("入职时间：1月上旬-下旬", ("2027-01-01", "2027-01-31")),
            ("1月15日至月底到岗", ("2027-01-15", "2027-01-31")),
        ):
            with self.subTest(s=s):
                self.assertEqual(periods(s), [ends])
        self.assertEqual(
            periods("1-2月，7-8月两批实习"),
            [("2027-01-01", "2027-01-31"), ("2027-07-01", "2027-07-31")],
        )
        self.assertEqual(
            periods("2026年12月底或1月初到岗"),
            [("2026-12-21", "2026-12-31"), ("2027-01-01", "2027-01-10")],
        )
        self.assertEqual(
            periods("一月底或二月初实习"),
            [("2027-01-21", "2027-01-31"), ("2027-02-01", "2027-02-10")],
        )
        self.assertFalse(periods("1月或2月实习生招募"))

    def test_two_limits_intersect(self):
        for s in (
            "最早1月15日到岗，最迟2月1日到岗",
            "最早1月15日，最晚2月1日到岗",
            "最早1月15日到岗，最晚不超过2月1日",
        ):
            with self.subTest(s=s):
                self.assertEqual(periods(s), [("2027-01-15", "2027-02-01")])

    def test_ranges_allow_arrival_anywhere(self):
        for s in (
            "入职时间1月15日—2月15日",
            "1月15日至2月15日均可上岗",
            "1.15-2.15到岗",
            "2027.1.15至2027.2.15可入职",
            "在2027年1月15日~2027年2月15日之间到岗",
        ):
            with self.subTest(s=s):
                self.assertEqual(periods(s), [("2027-01-15", "2027-02-15")])
        self.assertEqual(periods("1月15-20日到岗"), [("2027-01-15", "2027-01-20")])
        self.assertEqual(periods("1-2月到岗"), [("2027-01-01", "2027-02-28")])

    def test_internship_start_distinct_from_period_coverage(self):
        for s in (
            "实习期：2027年1月15日至2027年8月1日",
            "实习时间为1月15日至8月1日",
            "2027年1月15日至8月1日全职实习",
            "实习周期2027.01.15-2027.08.01",
        ):
            with self.subTest(s=s):
                self.assertEqual(periods(s), [("2027-01-15", "2027-01-15")])
                self.assertEqual(check(s)["status"], "match")
                self.assertEqual(check(s, SUMMER)["status"], "miss")
                self.assertTrue(check(s)["evidence"])
        self.assertEqual(periods("实习时间：7月到8月"), [("2027-07-01", "2027-07-31")])

    def test_cross_year_and_announcement_anchor(self):
        self.assertEqual(
            periods("12月15日至1月10日可到岗"), [("2026-12-15", "2027-01-10")]
        )
        self.assertEqual(
            periods("入职时间2027年12月至次年2月"), [("2027-12-01", "2028-02-29")]
        )
        self.assertEqual(
            periods("2027年12月到2028年1月入职"), [("2027-12-01", "2028-01-31")]
        )
        self.assertEqual(periods("明年1月中旬开始实习"), [("2027-01-11", "2027-01-20")])
        self.assertEqual(
            periods("寒假实习", published=DAY, today=date(2028, 3, 10)),
            [("2027-01-01", "2027-02-28")],
        )
        self.assertEqual(
            check("暑期实习", SUMMER, published=date(2025, 12, 27))["status"], "miss"
        )

    def test_precise_start_narrows_project(self):
        s = "2027暑期实习招聘，1月面试，7月15日入职，实习三个月"
        self.assertEqual(periods(s), [("2027-07-15", "2027-07-15")])
        self.assertEqual(
            check(s, (date(2027, 6, 1), date(2027, 6, 30)))["status"], "miss"
        )
        self.assertEqual(check("寒假期间开放暑期实习招聘")["kind"], "summer")

    def test_options_are_not_one_continuous_range(self):
        for s in (
            "寒暑假均可",
            "寒假、暑期均可",
            "寒假或暑期实习项目",
            "暑假、寒假两档都可",
            "1月或7月可到岗",
            "1月入职或7月入职",
            "首批1月入职，第二批7月入职",
            "2027年7月/1月均可入职",
        ):
            with self.subTest(s=s):
                self.assertEqual(len(periods(s)), 2)
                self.assertEqual(check(s)["status"], "match")
                self.assertEqual(check(s, SUMMER)["status"], "match")
                self.assertEqual(
                    check(s, (date(2027, 4, 1), date(2027, 4, 30)))["status"], "miss"
                )

    def test_conflicts_and_invalid_dates_are_never_decisions(self):
        for s in (
            "暑期实习，须1月到岗",
            "入职位于上海，1月到岗；7月到岗",
            "最早7月入职，最晚2月入职",
            "2027年2月30日入职",
            "上岗时间：2027-02-29",
            "入职日期：2027.03.15-2027.01.15",
            "2027年13月到岗",
            "入职时间：0月2日",
            "绝对不能9月到岗",
        ):
            with self.subTest(s=s):
                self.assertEqual(check(s)["status"], "check")

    def test_short_unclear_phrases(self):
        for s, k in (
            ("尽快到岗", "immediate"),
            ("要求即刻入职", "immediate"),
            ("ASAP", "immediate"),
            ("实习时间面议", "rolling"),
            ("日常实习", "rolling"),
            ("滚动招募", "rolling"),
            ("春节后入职", "unknown"),
            ("农历新年前后可到岗", "unknown"),
            ("开学后可到岗", "unknown"),
            ("一周内入职", "unknown"),
            ("", "unknown"),
        ):
            with self.subTest(s=s):
                self.assertEqual(check(s)["kind"], k)
                self.assertEqual(check(s)["status"], "check")
                self.assertFalse(periods(s))
        self.assertEqual(check("6月入职优先")["status"], "check")
        self.assertEqual(check("首选6月入职")["status"], "check")
        self.assertEqual(check("6月入职优先", SUMMER)["status"], "match")

    def test_relative_phrases_never_move_on_reopen(self):
        self.assertEqual(
            periods("下月中旬入职", published=DAY), [("2027-01-11", "2027-01-20")]
        )
        self.assertEqual(
            periods("一周内到岗", published=DAY), [("2026-12-27", "2027-01-03")]
        )
        self.assertEqual(
            periods("下周到岗", published=DAY), [("2026-12-28", "2027-01-03")]
        )
        self.assertEqual(periods("收到通知后两周内到岗", published=DAY), [])
        self.assertEqual(periods("下月中旬入职"), [])

    def test_holiday_is_not_an_exact_seasonal_start(self):
        for phrase in ("春节后", "开学后", "过年前后", "年后"):
            info = check(f"寒假实习，{phrase}到岗")
            self.assertEqual(info["status"], "check")
            self.assertIn(phrase, info["evidence"])
        self.assertEqual(
            periods("寒假实习，2月15日（春节后）入职"), [("2027-02-15", "2027-02-15")]
        )
        self.assertEqual(
            periods("第一轮1月初面试，2月初可正式上班"), [("2027-02-01", "2027-02-10")]
        )

    def test_quarters_and_half_years(self):
        self.assertEqual(periods("2027年第一季度到岗"), [("2027-01-01", "2027-03-31")])
        self.assertEqual(periods("预计在2027Q3入职"), [("2027-07-01", "2027-09-30")])
        self.assertEqual(periods("2027下半年入职"), [("2027-07-01", "2027-12-31")])

    def test_english_dates_do_not_bleed_from_deadlines(self):
        for s in (
            "Expected start date: January 15, 2027",
            "Available from 15 January 2027",
            "Start date: Jan. 15th, 2027",
        ):
            with self.subTest(s=s):
                self.assertEqual(periods(s), [("2027-01-15", "2027-01-15")])
        self.assertEqual(
            check("2027 Summer Analyst. Application deadline: Jan 15, 2027")["status"],
            "miss",
        )
        self.assertEqual(
            periods("Internship Period: July–August 2027"),
            [("2027-07-01", "2027-07-31")],
        )
        self.assertEqual(
            periods("Start date: Before Jan 10, 2027"), [("", "2027-01-09")]
        )
        self.assertEqual(
            periods("Start date: After Jan 10, 2027"), [("2027-01-11", "")]
        )
        self.assertEqual(periods("Start date: By Jan 10, 2027"), [("", "2027-01-10")])

    def test_yesterdays_start_is_not_a_future_match(self):
        now = date(2027, 1, 20)
        for s in ("1月5日到岗", "最晚1月15日入职", "今年12月底到岗"):
            with self.subTest(s=s):
                result = check(s, today=now, published=DAY)
                self.assertEqual(result["status"], "miss")
                self.assertIn("已过", result["reason"])
        self.assertEqual(
            check("1月20日到岗", today=now, published=DAY)["status"], "match"
        )
        self.assertEqual(
            check("1月20日或2月1日到岗", today=date(2027, 1, 22), published=DAY)[
                "status"
            ],
            "match",
        )
        self.assertEqual(
            check("寒假实习", today=date(2027, 3, 1), published=DAY)["status"], "miss"
        )

    def test_explicit_overrides_duplicate_undated_heading(self):
        self.assertEqual(
            periods("寒假实习\n2028年寒假实习项目"), [("2028-01-01", "2028-02-29")]
        )
        self.assertEqual(
            periods("寒假实习生\n1月15日至1月31日均可入职"),
            [("2027-01-15", "2027-01-31")],
        )

    def test_evidence_and_json(self):
        s = "假设岗位，1月15日到岗。投递：demo＠example.invalid，电话13800000000，https://example.invalid/jobs/20270115。"
        v = check(s)
        self.assertEqual(v["status"], "match")
        self.assertIn("1月15日", v["evidence"])
        rendered = json.dumps(v, ensure_ascii=False)
        for t in ("@", "＠", "example.", "13800000000", "http", "https", "\n"):
            self.assertNotIn(t, rendered)
        self.assertIsInstance(json.loads(rendered), dict)

    def test_results_are_independent_and_input_is_bounded(self):
        s = "2027年暑期实习"
        previous = check(s)
        previous["ranges"].clear()
        self.assertTrue(periods(s))
        long_text = "岗位内容。" * 40000 + "\n2027年1月15日入职"
        self.assertEqual(check(long_text)["status"], "match")
        self.assertEqual(check("x" * 100000)["status"], "check")
        self.assertEqual(check("1月到岗" * 10000)["status"], "check")
        self.assertEqual(
            check("下月到岗", published=datetime(2026, 12, 27, 23, 0))["status"],
            "match",
        )
        with self.assertRaises(ValueError):
            check(s, WINTER[::-1])
        with self.assertRaises(TypeError):
            ip.match(s, "2027-01-01", WINTER[1], today=DAY)


if __name__ == "__main__":
    unittest.main()
