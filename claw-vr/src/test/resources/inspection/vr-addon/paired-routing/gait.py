"""Call move_trial after the neutral controller release in the owned CLAW VR scene."""
from copy import deepcopy
import time


def move_trial(d, public_frame, publish):
    frame=public_frame(d.session.state["hardwareFrame"])
    trial=deepcopy(frame)
    ctl=trial["left"]["controller"]
    assert not ctl["pressed"] and not ctl["touched"] and ctl["axes"]==[[0,0]]*5
    ctl["axes"][0][1]=1
    ctl["pressed"]=1<<32
    ctl["touched"]=1<<32
    if "packetNumber" in ctl: ctl["packetNumber"]+=1
    def sample(label):
        data=d.tool('inspect',{'kind':'world_observer','refs':['0x00000014'],'nodes':[{'ref':'0x00000014','name':n,'firstPerson':False} for n in ['CME L Thigh [LThg]','CME R Thigh [RThg]','NPC L Foot [Lft ]','NPC R Foot [Lft ]']]})
        d.record('gait-'+label,data)
    d.observe('0x000CDD84')
    prefs=d.record('forward-settings', [d.pap("Utility","GetINIBool","bool",[k]) for k in ("bDirectMovementWithWands:VRInput","bEnableTouchpadQuickTeleport:VRInput")])
    if prefs!=[True,False] or not d.pap("Game","IsMovementControlsEnabled","bool"):
        d.record("gait-source-error","movement controls unavailable")
        return
    sample('before')
    try:
        publish(d,trial)
        time.sleep(.42)
        sample('moving')
        time.sleep(.52)
        sample('moving2')
    except Exception as error:
        d.record('gait-source-error',str(error))
    finally:
        publish(d,frame)
    time.sleep(1.2)
    sample('after')
    d.observe('0x000CDD84')
