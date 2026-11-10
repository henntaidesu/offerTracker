"""Site sync jobs, keyed by source. Each scraper module lives next to this file."""
from .base import SyncJob

JOBS: dict[str, SyncJob] = {
    "offerbox": SyncJob(
        source="offerbox",
        label="OfferBox",
        module="app.sync.offerbox",
        status_map=[("承認待ち", "new"), ("承認済", "casual"), ("内定", "offered"),
                    ("辞退", "declined"), ("期限切れ", "closed"), ("終了", "closed"), ("見送", "closed")],
    ),
    "techoffer": SyncJob(
        source="techoffer",
        label="TechOffer",
        module="app.sync.techoffer",
        status_map=[("未回答", "new"), ("保留", "reviewing"), ("受諾", "casual"), ("選考", "interviewing"),
                    ("内定", "offered"), ("辞退", "declined"), ("終了", "closed")],
    ),
}
