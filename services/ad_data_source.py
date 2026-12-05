"""Future read-only data source seam. No Meta credentials or network calls yet."""
from typing import Protocol,Iterable
from datetime import date
from domain.ad_performance import PerformanceDraft

class AdDataSource(Protocol):
    def fetch_records(self,start:date,end:date)->Iterable[PerformanceDraft]: ...

class MetaAdsDataSource:
    """Reserved adapter; mapping external IDs, attribution and deduplication is future work."""
    def fetch_records(self,start:date,end:date)->Iterable[PerformanceDraft]:
        raise NotImplementedError("Meta Ads API尚未接入；当前版本仅支持手动录入。")
