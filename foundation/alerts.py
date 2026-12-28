"""Opt-in local monitoring of explicitly allowlisted HA sensors.
No arbitrary actions, external prompts, or claims of emergency protection.
"""
from datetime import datetime,timezone,timedelta
from threading import Event,Thread
import math
from .home import HomeError

class Alerts:
    def __init__(self,home,state,rules=()):
        if not isinstance(rules,list) and rules!=():raise ValueError("Invalid alert rules")
        if len(rules)>20 or (rules and home.simulated):raise ValueError("Alerts require live home")
        self.home=home;self.state=state;self.rules=[];self.stop_event=Event();self.thread=None
        seen=set()
        for rule in rules:
            if not isinstance(rule,dict):raise ValueError("Invalid alert rule")
            entity=rule.get("entity");mode=rule.get("mode");value=rule.get("value")
            if entity not in home.devices or mode not in ("equals","below","unavailable") or (entity,mode) in seen:
                raise ValueError("Alert must target an assigned entity")
            if mode=="equals" and (not isinstance(value,str) or len(value)>40):raise ValueError("Invalid alert state")
            if mode=="below" and (type(value) not in (int,float) or not math.isfinite(value)):raise ValueError("Invalid threshold")
            self.rules.append((entity,mode,value));seen.add((entity,mode))
    def tick(self):
        for entity,mode,value in self.rules:
            try:current=self.home.read(entity)
            except HomeError:current="unavailable"
            if mode=="unavailable":active=current in ("unknown","unavailable")
            elif mode=="equals":active=current==value
            else:
                try:active=float(current)<value
                except (ValueError,TypeError):active=False
            key="alert:"+entity+":"+mode
            if active and self.state.setting(key)!="on":
                label=self.home.devices[entity].label
                reason={"equals":"זוהה מצב שהוגדר להתראה","below":"הערך מתחת לסף שהוגדר","unavailable":"המכשיר אינו זמין"}[mode]
                self.state.add_reminder(label+": "+reason,datetime.now(timezone.utc)+timedelta(seconds=5))
                self.state.set_setting(key,"on")
            elif not active and current not in ("unknown","unavailable"):self.state.set_setting(key,"off")
    def start(self):
        if not self.rules:return
        self.stop_event.clear()
        def run():
            while not self.stop_event.is_set():
                try:self.tick()
                except Exception:pass
                self.stop_event.wait(60)
        self.thread=Thread(target=run,daemon=True,name="atlas-alerts")
        self.thread.start()
    def stop(self):
        self.stop_event.set()
        if self.thread:self.thread.join(timeout=10)
