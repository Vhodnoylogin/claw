Scriptname CLAWPhysicsLoadRelay extends ReferenceAlias

; Optional separate player alias on the SAME quest. Never uses an actor slot.
Event OnPlayerLoadGame()
  If CLAWPhysicsNative.GetModelIdentity() == ""
    Return
  EndIf
  CLAWPhysicsHost host = GetOwningQuest() as CLAWPhysicsHost
  If host != None
    Bool ordinary = host.SavedOrdinaryPlayer()
    If host.NotifySessionChanged()
      host.ScheduleOrdinaryContacts(ordinary)
    EndIf
  EndIf
EndEvent
