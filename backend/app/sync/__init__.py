"""Site sync jobs, keyed by source. Each scraper module lives next to this file."""
from .base import SyncJob, login_status, save_login

JOBS: dict[str, SyncJob] = {
    "offerbox": SyncJob(
        source="offerbox",
        label="OfferBox",
        module="app.sync.offerbox",
        status_map=[("承認待ち", "reviewing"), ("再オファー", "reviewing"), ("承認済", "interviewing"), ("内定", "offered"),
                    # 自動取り消し / 期限切れ = timed out without a reply: treated as declined
                    ("辞退", "declined"), ("取り消し", "declined"), ("取消", "declined"), ("期限切れ", "declined"),
                    ("終了", "closed"), ("見送", "closed")],
    ),
    "techoffer": SyncJob(
        source="techoffer",
        label="TechOffer",
        module="app.sync.techoffer",
        status_map=[("未回答", "reviewing"), ("保留", "reviewing"), ("内定", "offered"), ("受諾", "interviewing"),
                    ("選考", "interviewing"), ("辞退", "declined"), ("終了", "closed")],
    ),
}
