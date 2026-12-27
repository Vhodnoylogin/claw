Scriptname CLAWContactReadback Hidden

Int Function PlayerSex() Global
  Return Game.GetPlayer().GetLeveledActorBase().GetSex()
EndFunction

; Vanilla initializes the Companions quest asynchronously on a new game.
; Wait only for the normal transition. Never advance a quest from a probe.
Int Function AwaitInitializer() Global
  Quest initializer = Game.GetFormFromFile(0x0004B2D9, "Skyrim.esm") as Quest
  If !initializer
    Return -1
  EndIf
  Int ticks = 15
  While ticks > 0 && initializer.GetCurrentStageID() == 0
    Utility.Wait(0.5)
    ticks -= 1
  EndWhile
  Return initializer.GetCurrentStageID()
EndFunction

; Fail the trial before any extended hold if the runtime posture was refused.
Bool Function ViewReady() Global
  Actor player = Game.GetPlayer()
  Int attempts = 12
  While attempts > 0
    If NetImmerse.HasNode(player, "SHIELD", False) && NetImmerse.HasNode(player, "NPC L Hand [XHnd]", False) && NetImmerse.HasNode(player, "NPC R Thigh [XThg]", False)
      Return True
    EndIf
    Utility.Wait(0.25)
    attempts -= 1
  EndWhile
  Return False
EndFunction

String Function Read(Int slot, Float delay = 0.65) Global
  Utility.WaitMenuMode(delay)
  CLAWPhysicsHost host = CLAWPhysicsControl.GetHost()
  If host == None
    Return "host unavailable"
  EndIf
  CLAWPhysicsActor helper = host.SlotAt(slot)
  If helper == None
    Return "unbound|" + host.GetLastError()
  EndIf
  Return "sex=" + Game.GetPlayer().GetLeveledActorBase().GetSex() + "|active=" + host.IntegrationEnabled() + "|generation=" + helper.GetModelGeneration() + "|status=" + helper.GetStatus() + "|ledger=" + helper.GetAcceptedLedgerCount() + "|host=" + host.GetLastError() + "|helper=" + helper.GetLastError()
EndFunction

; Only the newly created, throwaway test reference is ever released here.
String Function CheckNpc(Bool keepUntilExit = False) Global
  ActorBase template = Game.GetFormFromFile(2048, "test_CLAW - VR CBPC Contact Fixture.esp") as ActorBase
  If template == None
    Return "No fixture"
  EndIf
  Actor player = Game.GetPlayer()
  Actor npc = player.PlaceAtMe(template, 1, False, False) as Actor
  If npc == None || npc == player || npc.GetActorBase() != template
    Return "Missing independent actor"
  EndIf
  ; Only this disposable reference is restrained. A wand crossing the body
  ; can otherwise trigger combat, displace the target and block the driver.
  npc.SetActorValue("Aggression", 0.0)
  npc.StopCombat()
  npc.BlockActivation(True)
  npc.SetGhost(True)
  npc.SetRestrained(True)
  npc.SetDontMove(True)
  npc.SetHeadTracking(False)
  ; Use the side of the room so the control cannot cover the player's view.
  npc.MoveTo(player, 160.0, 0.0, 0.0)
  Utility.Wait(3.0)
  CLAWPhysicsHost host = CLAWPhysicsControl.GetHost()
  Int index = 1
  String summary = "No owned slot"
  While host != None && index < host.GetSlotCount()
    CLAWPhysicsActor helper = host.SlotAt(index)
    If helper != None && helper.GetActorReference() == npc
      summary = "slot=" + index + "|status=" + helper.GetStatus() + "|ledger=" + helper.GetAcceptedLedgerCount() + "|error=" + helper.GetLastError()
    EndIf
    index += 1
  EndWhile
  summary = summary + "|form=" + npc.GetFormID() + "|loaded=" + npc.Is3DLoaded() + "|host=" + host.GetLastError()
  If !keepUntilExit
    npc.Disable()
    npc.Delete()
  EndIf
  Return summary
EndFunction
