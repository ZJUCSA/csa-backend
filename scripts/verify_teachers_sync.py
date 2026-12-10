"""
职责范围：验证教师标准主页同步、草稿生成、审核发布和失败回退行为。
功能边界：本脚本使用本地 HTML fixture 和 fake session，不请求真实源站、不修改缓存文件、不验证登录权限。
"""

import sys
from pathlib import Path

import requests


PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from services.teachers_cache import load_teacher_store
from services.teachers_sync import (
    apply_draft_changes,
    build_objective_text,
    parse_standard_zju_profile,
    refresh_draft_against_published,
    sync_teacher_store,
)


DU_WENLIANG_FIXTURE = """
<html><body>
  <p>Wenliang Du</p><p>博士</p><p>求是讲席教授</p><p>|</p><p>博士生导师</p>
  <p>单位</p><p>计算机科学与技术学院</p>
  <p>邮箱</p><p>wenliangdu-new@zju.edu.cn</p>
  <p>研究方向</p><p>网络空间安全，系统安全，网络仿真</p>
</body></html>
"""

LIN_FENG_FIXTURE = """
<html><body>
  <p>林峰</p><p>博士</p><p>百人计划研究员</p><p>|</p><p>博士生导师</p>
  <p>单位</p><p>计算机科学与技术学院</p>
  <p>邮箱</p><p>flin@zju.edu.cn</p>
  <p>研究方向</p><p>智能网联车安全，物联网安全，人工智能安全，无线感知攻防，生物识别身份认证</p>
</body></html>
"""


class FakeResponse:
    def __init__(self, text: str) -> None:
        self.text = text
        self.status_code = 200
        self.encoding = "utf-8"
        self.apparent_encoding = "utf-8"

    def raise_for_status(self) -> None:
        return None


class FixtureSession:
    def __init__(self, responses: dict[str, str]) -> None:
        self.responses = responses

    def get(self, url: str, **kwargs):
        if url not in self.responses:
            raise requests.ConnectionError(f"missing fixture for {url}")

        return FakeResponse(self.responses[url])


class FailingSession:
    def get(self, url: str, **kwargs):
        raise requests.ConnectionError("forced offline")


def main():
    store = load_teacher_store()
    extracted = parse_standard_zju_profile(DU_WENLIANG_FIXTURE, expected_name="杜文亮")
    assert extracted["email"] == "wenliangdu-new@zju.edu.cn"
    assert extracted["research_areas"] == ["网络空间安全", "系统安全", "网络仿真"]
    summary, bio = build_objective_text("杜文亮", "求是讲席教授 | 博士生导师", extracted["research_areas"])
    assert "公开资料显示" not in summary
    assert "公开资料显示" not in bio

    fixture_session = FixtureSession(
        {
            "https://person.zju.edu.cn/wenliangdu": DU_WENLIANG_FIXTURE,
            "https://person.zju.edu.cn/flin": LIN_FENG_FIXTURE,
        }
    )
    sync_result = sync_teacher_store(store, session=fixture_session)
    synced = {record.id: record for record in sync_result.data.items}

    assert synced["li-song"].draft.status == "no_source"
    assert synced["du-wenliang"].draft.status == "pending"
    assert synced["lin-feng"].draft.status in {"pending", "no_change"}
    assert synced["shen-dakun"].draft.status == "no_source"

    before_email = synced["du-wenliang"].published.email
    assert before_email == "wenliangdu@zju.edu.cn"

    published_record = apply_draft_changes(synced["du-wenliang"], fields=["email"])
    assert published_record.published.email == "wenliangdu-new@zju.edu.cn"
    assert published_record.draft.status in {"pending", "applied"}

    manually_saved_record = synced["du-wenliang"].model_copy(deep=True)
    manually_saved_record.published.email = "wenliangdu-new@zju.edu.cn"
    refreshed_record = refresh_draft_against_published(manually_saved_record)
    assert all(change.field != "email" for change in refreshed_record.draft.changes)

    failed_result = sync_teacher_store(store, target_ids={"du-wenliang"}, session=FailingSession())
    failed = {record.id: record for record in failed_result.data.items}
    assert failed["du-wenliang"].draft.status == "failed"
    assert failed["du-wenliang"].published.email == "wenliangdu@zju.edu.cn"

    print("teachers sync verification passed")


if __name__ == "__main__":
    main()
