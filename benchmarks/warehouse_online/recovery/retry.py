"""Reopen only a silent, invalidated attempt on fresh evidence of the same track."""
class Attempts:
    def __init__(self):
        self.jobs={}

    def eligible(self, row):
        if not row.get("printed") or row["label"]!="box" or row["age_ms"]>250:
            return False
        key=(row["session"], row["sequence"], row["track_id"])
        if not key[-1]:
            return False
        prior=self.jobs.get(key)
        if not prior:
            return True
        origin,future,count=prior
        if count>=2 or not future.done() or row["source_ns"]<=origin["source_ns"]:
            return False
        result=future.result()
        return (not result["chunks"] and result["status"] in
                ("lost","id_changed_or_unreadable","unconfirmed","expired"))

    def remember(self, row, job):
        key=(row["session"],row["sequence"],row["track_id"])
        self.jobs[key]=(row,job,2 if key in self.jobs else 1)
