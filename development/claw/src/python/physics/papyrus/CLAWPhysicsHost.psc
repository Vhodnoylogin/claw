Scriptname CLAWPhysicsHost extends Quest

; Optional finite controller. The separate wiring recipe supplies the quest.
; Configure 1..16 distinct OPTIONAL aliases on this quest, each with our helper.
; Configuration is copied once. Keep the quest/aliases alive until all ledgers clear.
CLAWPhysicsActor[] Property ActorSlots Auto
Bool Property IntegrationOptIn = False Auto
; The VR Body quest is shared. Standard has no compiled contact model.
Bool Property OrdinaryContactsInstalled = False Auto
Int _ordinaryAttempts = 0
String _ordinaryRuntime = ""
Bool _ordinaryPlayerBound = False
Bool _ordinaryPopulationBound = False
Bool _resumePlayer = False

CLAWPhysicsActor[] _slots
Int _slotCount = 0
Bool _busy = False
String _error = ""
String _lastResetEvidence = ""
Int _sessionGeneration = 0
Int _enabledGeneration = -1
String _activationEvidence = ""
String _runtimeSession = ""
Bool[] _automatic
String[] _automaticEvidence
Bool[] _automaticProvider
Bool[] _automaticIndices
Bool[] _automaticFit
String[] _automaticLifecycle
Bool[] _populationSlots
Bool _populationEnabled = False
String _populationEvidence = ""
String _populationModel = ""
Bool[] _retirementPending
Actor[] _retirementActors
String[] _retirementRuntime

Event OnInit()
  ScheduleOrdinaryContacts()
EndEvent

; Read the saved grant before revoking it. An explicit integration cannot
; be converted to an ordinary one by a load or a provider notification.
Bool Function SavedOrdinaryPlayer()
  If !OrdinaryContactsInstalled || _busy || !_ordinaryPlayerBound || _ordinaryRuntime == "" || _ordinaryRuntime != _runtimeSession
    Return False
  EndIf
  Return IntegrationOptIn && _enabledGeneration == _sessionGeneration && Initialize() && _automatic[0] && !_retirementPending[0] && !_populationSlots[0]
EndFunction

Function ScheduleOrdinaryContacts(Bool loadedPlayer = False)
  If CLAWPhysicsNative.GetModelIdentity() == ""
    Return
  EndIf
  _resumePlayer = loadedPlayer
  If OrdinaryContactsInstalled
    _ordinaryAttempts = 0
    RegisterForSingleUpdate(1.0)
  EndIf
EndFunction

Event OnUpdate()
  If !OrdinaryContactsInstalled
    Return
  EndIf
  If CLAWPhysicsNative.GetModelIdentity() == ""
    Return
  EndIf
  _ordinaryAttempts += 1
  If !StartOrdinaryContacts() && _ordinaryAttempts < 8
    RegisterForSingleUpdate(1.0)
  EndIf
EndEvent

Bool Function StartOrdinaryContacts()
  If !OrdinaryContactsInstalled || _busy || !IsRunning() || Game.GetPlayer() == None
    Return False
  EndIf
  If IntegrationEnabled() && _runtimeSession != _ordinaryRuntime
    Return True ; Do not replace an existing explicit session.
  EndIf
  String world = CLAWPhysicsNative.OrdinaryContactWorld()
  If world == ""
    Return False ; No release provider witness yet.
  EndIf
  Actor player = Game.GetPlayer()
  If _ordinaryRuntime == "" || !RuntimeCurrent(_ordinaryRuntime)
    String runtime
    Bool resume = _resumePlayer
    If HasRememberedCapsules()
      If !resume
        Fail(-6, "Saved contacts require verified cleanup/reset before ordinary activation")
        Return True
      EndIf
      runtime = BeginSavedPlayer(player, world)
    Else
      resume = False
      runtime = CLAWPhysicsNative.BeginOrdinaryContactWorld(world)
    EndIf
    If runtime == ""
      Return False
    EndIf
    If !NotifySessionChanged(runtime) || !EnableIntegration(GetSessionGeneration(), "CLAW ordinary stock VR contact", runtime)
      CLAWPhysicsNative.EndSession(runtime)
      Return False
    EndIf
    _ordinaryRuntime = runtime
    _resumePlayer = resume
  EndIf
  If !IntegrationEnabled()
    Return False
  EndIf
  ; Player owns slot 0. Wait for the real native actor context if registration
  ; is not ready. No NPC subscription is enabled ahead of the player.
  If !_ordinaryPlayerBound
    If _resumePlayer
      _busy = True
      Bool rebound = RebindSavedPlayer(player, _ordinaryRuntime)
      _busy = False
      If !rebound
        Return False
      EndIf
    ElseIf Assign(0, player) != 0 || EnableAutomatic(0, player, "CLAW ordinary stock VR player", True, True, True, _ordinaryRuntime) != 0
      Return False
    EndIf
    _ordinaryPlayerBound = True
  EndIf
  ; A bool from EnableAutomatic only admits a queued native request.
  ; Population subscription waits for committed player ownership.
  If !CLAWPhysicsNative.ActorCurrent(player)
    If !_resumePlayer
      _ordinaryPlayerBound = False
    EndIf
    Return False
  EndIf
  _resumePlayer = False
  If !_ordinaryPopulationBound
    If EnableAutomaticPopulation("CLAW ordinary stock VR known-loaded beasts", True, True, True, _ordinaryRuntime) != 0
      Return False
    EndIf
    _ordinaryPopulationBound = True
  EndIf
  Return True
EndFunction

String Function BeginSavedPlayer(Actor player, String world)
  If !_resumePlayer || !Initialize() || !_retirementPending[0] || _retirementActors[0] != player || _retirementRuntime[0] != ""
    Return ""
  EndIf
  If ActorInOtherSlot(0, player) || CLAWPhysicsNative.GetModelIdentity() != CLAWPhysicsData.ModelIdentity()
    Return ""
  EndIf
  Int slot = 1
  While slot < _slotCount
    If _retirementPending[slot] || _slots[slot].GetAcceptedLedgerCount() > 0
      Return ""
    EndIf
    slot += 1
  EndWhile
  Return _slots[0].BeginLoadedPlayer(player, world)
EndFunction

; The native begin verified a fresh world with no outstanding observers.
; Replace only that old observer. Never clear the saved provider ledger.
Bool Function RebindSavedPlayer(Actor player, String runtime)
  If !_busy || !_resumePlayer || runtime != _ordinaryRuntime || !RuntimeCurrent(runtime) || !IntegrationEnabled()
    Return False
  EndIf
  CLAWPhysicsActor helper = _slots[0]
  If !_retirementPending[0] || _retirementActors[0] != player || _retirementRuntime[0] != "" || ActorInOtherSlot(0, player)
    Return False
  EndIf
  If !_automaticProvider[0] || !_automaticIndices[0] || !_automaticFit[0] || !helper.QualifyForActor(player, helper.GetModelGeneration(), _automaticEvidence[0], True, True, True)
    Return False
  EndIf
  RegisterForModEvent("CLAWPhysics_Observation", "OnPhysicsObservation")
  _retirementPending[0] = False
  _automaticLifecycle[0] = ""
  _automatic[0] = RegisterAutomatic(0, player, runtime, True)
  If !_automatic[0]
    _retirementPending[0] = True
    Return False
  EndIf
  _retirementActors[0] = None
  Return True
EndFunction

Int Function GetSessionGeneration()
  Return _sessionGeneration
EndFunction

Bool Function IntegrationEnabled()
  Return IntegrationOptIn && _enabledGeneration == _sessionGeneration && _activationEvidence != "" && RuntimeCurrent(_runtimeSession)
EndFunction

Bool Function RuntimeCurrent(String expectedRuntime)
  Return expectedRuntime != "" && expectedRuntime == CLAWPhysicsNative.GetSessionToken()
EndFunction

Bool Function EnableIntegration(Int expectedSessionGeneration, String evidence, String expectedRuntime = "")
  If !RuntimeCurrent(expectedRuntime) || _busy || evidence == "" || expectedSessionGeneration != _sessionGeneration || !IsRunning() || !Initialize()
    Return False
  EndIf
  If !RuntimeCurrent(expectedRuntime) || expectedSessionGeneration != _sessionGeneration
    Return False
  EndIf
  _runtimeSession = expectedRuntime
  _activationEvidence = evidence
  _enabledGeneration = expectedSessionGeneration
  IntegrationOptIn = True
  Return expectedSessionGeneration == _sessionGeneration && RuntimeCurrent(expectedRuntime)
EndFunction

String Function GetLastError()
  Return _error
EndFunction

String Function GetLastResetEvidence()
  Return _lastResetEvidence
EndFunction

Int Function Fail(Int code, String reason)
  _error = reason
  Return code
EndFunction

Bool Function Initialize()
  If !EnsureRetirementArrays()
    Fail(-6, "Native retirement context is incomplete; aliases retained")
    Return False
  EndIf
  If _slots.Length == 16 && _slotCount >= 1 && _slotCount <= 16
    EnsureAutomaticArrays()
    Return True
  EndIf
  If _slots.Length > 0 || _slotCount != 0 || ActorSlots.Length < 1 || ActorSlots.Length > 16
    Fail(-1, "Supply 1..16 optional actor aliases; no automatic allocation exists")
    Return False
  EndIf
  Int slot = 0
  While slot < ActorSlots.Length
    If ActorSlots[slot] == None || ActorSlots[slot].GetOwningQuest() != Self
      Fail(-1, "Every configured helper must belong to this quest")
      Return False
    EndIf
    Int other = 0
    While other < slot
      If ActorSlots[other] == ActorSlots[slot]
        Fail(-1, "The same alias cannot occupy two slots")
        Return False
      EndIf
      other += 1
    EndWhile
    slot += 1
  EndWhile
  CLAWPhysicsActor[] prepared = new CLAWPhysicsActor[16]
  slot = 0
  While slot < ActorSlots.Length
    prepared[slot] = ActorSlots[slot]
    slot += 1
  EndWhile
  _slotCount = ActorSlots.Length
  _slots = prepared
  EnsureAutomaticArrays()
  Return True
EndFunction

Bool Function EnsureRetirementArrays()
  ; The Skyrim VM reports zero length for an uninitialized array. Length
  ; checks avoid comparing an array through a cast of the untyped None literal.
  If _retirementPending.Length == 0 && _retirementActors.Length == 0 && _retirementRuntime.Length == 0
    _retirementPending = new Bool[16]
    _retirementActors = new Actor[16]
    _retirementRuntime = new String[16]
  EndIf
  ; Never rebuild an incomplete saved context and silently forget an old owner.
  Return _retirementPending.Length == 16 && _retirementActors.Length == 16 && _retirementRuntime.Length == 16
EndFunction

Function EnsureAutomaticArrays()
  If _automatic.Length == 16 && _automaticEvidence.Length == 16 && _automaticLifecycle.Length == 16 && _automaticProvider.Length == 16 && _automaticIndices.Length == 16 && _automaticFit.Length == 16 && _populationSlots.Length == 16
    Return
  EndIf
  ; Older saves keep their aliases/cleanup ledgers; new automatic policy starts off.
  _automatic = new Bool[16]
  _automaticEvidence = new String[16]
  _automaticProvider = new Bool[16]
  _automaticIndices = new Bool[16]
  _automaticFit = new Bool[16]
  _automaticLifecycle = new String[16]
  _populationSlots = new Bool[16]
EndFunction

Int Function EnableAutomaticPopulation(String evidence, Bool provider, Bool exclusiveIndices, Bool fittedDomain, String expectedRuntime = "")
  If !RuntimeCurrent(expectedRuntime) || expectedRuntime != _runtimeSession
    Return Fail(-6, "Explicit current runtime session is required")
  EndIf
  If _busy
    Return -8
  EndIf
  If !IntegrationEnabled() || !Initialize()
    Return Fail(-6, "Current-session integration opt-in is required")
  EndIf
  If evidence == "" || !provider || !exclusiveIndices || !fittedDomain
    Return Fail(-5, "Qualify the actual provider, index range and all matching population body resources")
  EndIf
  If CLAWPhysicsData.NativeFitRequired() && CLAWPhysicsNative.GetModelIdentity() != CLAWPhysicsData.ModelIdentity()
    Return Fail(-5, "Population host and native model identities differ")
  EndIf
  _populationEvidence = evidence
  _populationModel = CLAWPhysicsData.ModelIdentity()
  RegisterForModEvent("CLAWPhysics_Candidate", "OnPhysicsCandidate")
  _populationEnabled = CLAWPhysicsNative.SetPopulationEnabled(True, expectedRuntime)
  If !_populationEnabled
    Return Fail(-5, "Native population registry is unavailable")
  EndIf
  Return 0
EndFunction

Function DisableAutomaticPopulation()
  _populationEnabled = False
  CLAWPhysicsNative.SetPopulationEnabled(False, _runtimeSession)
  If !Initialize()
    Return
  EndIf
  Int index = 0
  While index < _slotCount
    If _populationSlots[index]
      ; Cleanup may retain its exact former actor. Never evict a pending ledger.
      Release(index)
    EndIf
    index += 1
  EndWhile
EndFunction

Function OnPhysicsCandidate(String eventName, String kind, Float unused, Form sender)
  String expectedRuntime = _runtimeSession
  If _busy || !_populationEnabled || !IntegrationEnabled() || !Initialize()
    Return
  EndIf
  If _populationModel != CLAWPhysicsData.ModelIdentity()
    _populationEnabled = False
    CLAWPhysicsNative.SetPopulationEnabled(False, _runtimeSession)
    Fail(-5, "Population capsule model changed; fresh explicit qualification required")
    Return
  EndIf
  Actor target = sender as Actor
  If target == None || ActorInOtherSlot(-1, target)
    Return
  EndIf
  Int index = 0
  If _ordinaryRuntime != "" && expectedRuntime == _ordinaryRuntime
    If target == Game.GetPlayer()
      Return ; Slot 0 belongs to the separately qualified player route.
    EndIf
    index = 1
  EndIf
  While index < _slotCount
    CLAWPhysicsActor helper = _slots[index]
    If helper.GetActorReference() == None && helper.GetTrackedActor() == None && helper.GetAcceptedLedgerCount() == 0
      _busy = True
      Int assigned = AssignInternal(index, target)
      If assigned == 0
        Int activated = EnableAutomaticInternal(index, target, _populationEvidence, True, True, True, expectedRuntime, True)
        If activated == 0
          _populationSlots[index] = True
        Else
          ReleaseInternal(index)
        EndIf
      EndIf
      _busy = False
      Return
    EndIf
    index += 1
  EndWhile
  ; No free alias: retain every current actor/cleanup ledger and wait.
EndFunction

; The caller explicitly qualifies this actor/session and the matching fitted
; model. This is a real opt-in path; every bool and evidence is then bound to
; this alias's actor. It never chooses an actor or guesses provider ownership.
Int Function EnableAutomatic(Int index, Actor target, String evidence, Bool provider, Bool exclusiveIndices, Bool fittedDomain, String expectedRuntime = "")
  If _busy
    Return -8
  EndIf
  _busy = True
  Int outcome = EnableAutomaticInternal(index, target, evidence, provider, exclusiveIndices, fittedDomain, expectedRuntime, False)
  _busy = False
  Return outcome
EndFunction

Int Function EnableAutomaticInternal(Int index, Actor target, String evidence, Bool provider, Bool exclusiveIndices, Bool fittedDomain, String expectedRuntime, Bool initialPopulation)
  If !RuntimeCurrent(expectedRuntime) || expectedRuntime != _runtimeSession || !IntegrationEnabled()
    Return Fail(-6, "Current-session integration opt-in is required")
  EndIf
  CLAWPhysicsActor helper = SlotAt(index)
  If helper == None || target == None || helper.GetActorReference() != target || ActorInOtherSlot(index, target) || evidence == ""
    Return Fail(-1, "Automatic observer requires the exact uniquely assigned actor and evidence")
  EndIf
  If !provider || !exclusiveIndices || !fittedDomain
    Return Fail(-5, "Explicit provider, exclusive index ownership and fitted domain qualification are required")
  EndIf
  If CLAWPhysicsData.NativeFitRequired() && CLAWPhysicsNative.GetModelIdentity() != CLAWPhysicsData.ModelIdentity()
    Return Fail(-5, "Distribution DLL and Papyrus capsule model identities differ")
  EndIf
  ; A new grant never retires indices from an old provider. Cleanup uses the
  ; old authority; unsafe/unreported ledgers need the separate reset acknowledgment.
  If helper.GetAcceptedLedgerCount() > 0
    helper.Cleanup()
  EndIf
  If helper.GetAcceptedLedgerCount() > 0
    Return Fail(-5, "Retire the exact previous capsule ledger before a new grant")
  EndIf
  If !CompleteNativeRetirement(index, helper)
    Return Fail(-3, "Complete the former observer retirement before a new grant")
  EndIf
  If !RuntimeCurrent(expectedRuntime) || expectedRuntime != _runtimeSession
    Return Fail(-6, "Runtime session changed while enabling observer")
  EndIf
  If !helper.QualifyForActor(target, helper.GetModelGeneration(), evidence, provider, exclusiveIndices, fittedDomain)
    Return Fail(-5, "Actor qualification changed while enabling its observer")
  EndIf
  _automatic[index] = True
  _automaticEvidence[index] = evidence
  _automaticProvider[index] = provider
  _automaticIndices[index] = exclusiveIndices
  _automaticFit[index] = fittedDomain
  _automaticLifecycle[index] = ""
  RegisterForModEvent("CLAWPhysics_Observation", "OnPhysicsObservation")
  If !RegisterAutomatic(index, target, expectedRuntime, True, initialPopulation)
    _automatic[index] = False
    Return Fail(-5, "Native observer registration was refused")
  EndIf
  Return 0
EndFunction

Bool Function RegisterAutomatic(Int index, Actor target, String expectedRuntime, Bool qualified = False, Bool initialPopulation = False)
  If _retirementPending[index] || !RuntimeCurrent(expectedRuntime) || expectedRuntime != _runtimeSession
    Return False
  EndIf
  String[] names = new String[32]
  Int count = CLAWPhysicsData.MorphCount()
  If count < 1 || count > 32
    Return False
  EndIf
  ; Exact-length array: generated model names remain the single source of order.
  names = Utility.CreateStringArray(count)
  Int morph = 0
  While morph < count
    names[morph] = CLAWPhysicsData.MorphName(morph)
    morph += 1
  EndWhile
  If initialPopulation
    Return CLAWPhysicsNative.RegisterInitialActor(target, _slots[index].GetModelGeneration(), names, CLAWPhysicsData.ModelIdentity(), _automaticEvidence[index], expectedRuntime)
  ElseIf qualified
    Return CLAWPhysicsNative.RegisterQualifiedActor(target, _slots[index].GetModelGeneration(), names, CLAWPhysicsData.ModelIdentity(), _automaticEvidence[index], expectedRuntime)
  EndIf
  Return CLAWPhysicsNative.RegisterActor(target, _slots[index].GetModelGeneration(), names, CLAWPhysicsData.ModelIdentity(), _automaticEvidence[index], expectedRuntime)
EndFunction

Bool Function DisableAutomatic(Int index)
  String expectedRuntime = _runtimeSession
  Return DisableAutomaticForRuntime(index, expectedRuntime)
EndFunction

Bool Function DisableAutomaticForRuntime(Int index, String expectedRuntime)
  CLAWPhysicsActor helper = SlotAt(index)
  If helper == None
    Return False
  EndIf
  RememberNativeRetirement(index, helper, expectedRuntime)
  Bool nativeOwner = _retirementPending[index]
  _automatic[index] = False
  Actor target = _retirementActors[index]
  expectedRuntime = _retirementRuntime[index]
  If nativeOwner && target != None
    If helper.GetAcceptedLedgerCount() > 0
      CLAWPhysicsNative.UnregisterActor(target, True, expectedRuntime)
    Else
      ; EndSession can supply its explicit new retirement token while the Host
      ; still caches the old integration token. Empty retirement needs only the
      ; exact stored token at the native boundary, not an active integration.
      CompleteNativeRetirement(index, helper)
    EndIf
  EndIf
  Return nativeOwner
EndFunction

; SKSE dispatches the registered callback by function name. PEX has the same
; callable representation for a void function and an event handler.
Function OnPhysicsObservation(String eventName, String kind, Float tokenValue, Form sender)
  String expectedRuntime = _runtimeSession
  ; Native retries unacknowledged observations on bounded scans.
  If _busy || !IntegrationEnabled() || !Initialize()
    Return
  EndIf
  Actor target = sender as Actor
  If target == None
    Return
  EndIf
  Int index = 0
  While index < _slotCount
    If _automatic[index] && _slots[index].GetActorReference() == target
      _busy = True
      ProcessAutomatic(index, target, kind, tokenValue as Int, expectedRuntime)
      _busy = False
      Return
    EndIf
    index += 1
  EndWhile
EndFunction

Function ProcessAutomatic(Int index, Actor target, String kind, Int token, String expectedRuntime)
  If !RuntimeCurrent(expectedRuntime) || expectedRuntime != _runtimeSession
    Return
  EndIf
  ; Event names are wakeups. Native cached authority decides whether they remain current.
  If kind != "snapshot" && kind != "pose" && kind != "refit" && !CLAWPhysicsNative.ConditionCurrent(target, kind, expectedRuntime)
    Return
  EndIf
  CLAWPhysicsActor helper = _slots[index]
  If ActorInOtherSlot(index, target)
    DisableAutomatic(index)
    Fail(-2, "Duplicate alias ownership disabled automatic observer")
    Return
  EndIf
  Int generation = helper.GetModelGeneration()
  If kind == "snapshot" || kind == "pose"
    If !CLAWPhysicsNative.ClaimSnapshot(target, generation, token)
      ; Ordinary snapshots may wake an already waiting lifecycle renewal. A pose
      ; event has no such authority, and the cleanup is scoped to this generation.
      If kind == "snapshot" && CLAWPhysicsNative.ConditionCurrent(target, "renew", expectedRuntime) && helper.CleanupGeneration(generation) != 8 && helper.GetAcceptedLedgerCount() == 0
        If helper.QualifyForActor(target, generation, _automaticEvidence[index], _automaticProvider[index], _automaticIndices[index], _automaticFit[index])
          RegisterAutomatic(index, target, expectedRuntime)
        EndIf
      EndIf
      Return
    EndIf
    Float[] values = CLAWPhysicsNative.GetValues(target, generation, token)
    Int outcome
    ; Both initial and incremental VR offers carry posed geometry. Only a
    ; true delta event has a predecessor and may report incremental acceptance.
    If kind == "pose" || CLAWPhysicsData.ContactMapRequired()
      outcome = helper.SynchronizePose(target, values, _automaticEvidence[index], token)
    Else
      outcome = helper.SynchronizeMorphs(target, values, _automaticEvidence[index], True, token)
    EndIf
    If outcome == 4
      Int acceptedMode = helper.AcceptedSnapshotMode(target, generation, token)
      If kind == "pose" && acceptedMode != 0
        CLAWPhysicsNative.AcknowledgePoseSnapshot(target, generation, token, acceptedMode == 2)
      ElseIf kind == "snapshot" && acceptedMode == 1
        CLAWPhysicsNative.AcknowledgeSnapshot(target, generation, token)
      EndIf
    ElseIf outcome == 6 && kind != "pose" && CLAWPhysicsNative.SnapshotCurrent(target, generation, token)
      ; Keep the native observation unacknowledged while old capsules need
      ; reported removal. The next bounded pass can retry after cleanup.
      helper.CleanupGeneration(generation)
    EndIf
    ; An accepted claim is already cleared by its ACK. A busy helper attempted
    ; no writes; any other unresolved result requires a fresh full snapshot.
    CLAWPhysicsNative.CancelSnapshot(target, generation, token, outcome == 8)
  ElseIf kind == "refit"
    ; A delayed old refit receipt cannot remove newly accepted current capsules.
    If CLAWPhysicsNative.RefitPending(target, generation, token)
      helper.CleanupGeneration(generation)
    EndIf
  ElseIf kind == "ready"
    If !helper.CanRenewContacts(target)
      If helper.Cleanup() == 8 || helper.GetAcceptedLedgerCount() > 0
        Return
      EndIf
    EndIf
    If helper.QualifyForActor(target, generation, _automaticEvidence[index], _automaticProvider[index], _automaticIndices[index], _automaticFit[index])
      _automaticLifecycle[index] = ""
      RegisterAutomatic(index, target, expectedRuntime)
    EndIf
  ElseIf kind == "human" || kind == "unloaded" || kind == "model"
    ; Preserve provider/index cleanup authority; model/fit acceptance expires.
    If _automaticLifecycle[index] != kind
      helper.MarkModelGenerationChanged()
      _automaticLifecycle[index] = kind
    EndIf
    If kind == "human" && helper.AwaitReceiverReturn(target)
      ; This receipt describes a dormant graph. The saved ledger is retained.
      CLAWPhysicsNative.AcknowledgeLifecycle(target, kind)
      Return
    EndIf
    Int cleanup = helper.Cleanup()
    If cleanup != 8 && helper.GetAcceptedLedgerCount() == 0
      CLAWPhysicsNative.AcknowledgeLifecycle(target, kind)
      If kind == "model"
        ; A changed model is never automatically qualified by the old policy.
        DisableAutomatic(index)
      EndIf
      If _populationSlots[index]
        ReleaseInternal(index)
      EndIf
      ; Released history cannot consume population initial admission again.
      ; A returning actor needs fresh explicit qualification of its actual resources.
    EndIf
  Else
    If kind == "identity" || kind == "provider"
      helper.ProviderQualified = False
      helper.ExclusiveIndexRange = False
    EndIf
    helper.MarkModelGenerationChanged()
    helper.Cleanup()
    DisableAutomatic(index)
    If _populationSlots[index] && helper.GetAcceptedLedgerCount() == 0
      ReleaseInternal(index)
    EndIf
    Fail(-5, "Native observer refused the current identity/provider/fitted domain")
  EndIf
EndFunction

CLAWPhysicsActor Function SlotAt(Int index)
  If !Initialize() || index < 0 || index >= _slotCount
    Return None
  EndIf
  Return _slots[index]
EndFunction

Int Function GetSlotCount()
  If !Initialize()
    Return 0
  EndIf
  Return _slotCount
EndFunction

Int Function GetSlotGeneration(Int index)
  CLAWPhysicsActor helper = SlotAt(index)
  If helper == None
    Return -1
  EndIf
  Return helper.GetModelGeneration()
EndFunction

Int Function GetSlotStatus(Int index)
  CLAWPhysicsActor helper = SlotAt(index)
  If helper == None
    Return -1
  EndIf
  Return helper.GetStatus()
EndFunction

Int Function GetSlotLedgerCount(Int index)
  CLAWPhysicsActor helper = SlotAt(index)
  If helper == None
    Return -1
  EndIf
  Return helper.GetAcceptedLedgerCount()
EndFunction

Bool Function HasRememberedCapsules()
  If !Initialize()
    ; Failure to inspect aliases is not proof that a stopped quest is empty.
    Return True
  EndIf
  Int slot = 0
  While slot < _slotCount
    If _retirementPending[slot] || _slots[slot].GetAcceptedLedgerCount() > 0
      Return True
    EndIf
    slot += 1
  EndWhile
  Return False
EndFunction

Bool Function ActorInOtherSlot(Int index, Actor target)
  Int slot = 0
  While slot < _slotCount
    If slot != index
      If _slots[slot].GetActorReference() == target || _slots[slot].GetTrackedActor() == target || (_retirementPending[slot] && _retirementActors[slot] == target)
        Return True
      EndIf
    EndIf
    slot += 1
  EndWhile
  Return False
EndFunction

Function RememberNativeRetirement(Int index, CLAWPhysicsActor helper, String expectedRuntime)
  If _retirementPending[index] || (!_automatic[index] && !helper.HasNativeOwner())
    Return
  EndIf
  ; Persist before any cleanup can clear the helper's native-owner flag. A later
  ; attempt must not mistake that cleared flag for completed native retirement.
  Actor previousNativeActor = helper.GetQualifiedActor()
  If previousNativeActor == None
    previousNativeActor = helper.GetActorReference()
  EndIf
  _retirementActors[index] = previousNativeActor
  _retirementRuntime[index] = expectedRuntime
  _retirementPending[index] = True
EndFunction

Bool Function CompleteNativeRetirement(Int index, CLAWPhysicsActor helper)
  If !_retirementPending[index]
    Return True
  EndIf
  Actor previousNativeActor = _retirementActors[index]
  String expectedRuntime = _retirementRuntime[index]
  If helper.GetAcceptedLedgerCount() > 0 || previousNativeActor == None || !RuntimeCurrent(expectedRuntime)
    Return False
  EndIf
  ; Void request: the session guards do not constitute provider/root readback.
  CLAWPhysicsNative.UnregisterActor(previousNativeActor, False, expectedRuntime)
  If !RuntimeCurrent(expectedRuntime)
    Return False
  EndIf
  If !helper.ClearRetiredNativeObservation(previousNativeActor)
    Return False
  EndIf
  If !RuntimeCurrent(expectedRuntime)
    Return False
  EndIf
  _retirementPending[index] = False
  _retirementActors[index] = None
  _retirementRuntime[index] = ""
  Return True
EndFunction

Function Revoke(CLAWPhysicsActor helper)
  helper.ProviderQualified = False
  helper.ExclusiveIndexRange = False
  helper.MarkModelGenerationChanged()
EndFunction

Int Function Assign(Int index, Actor target)
  If _busy
    Return -8
  EndIf
  _busy = True
  Int outcome = AssignInternal(index, target)
  _busy = False
  Return outcome
EndFunction

Int Function AssignInternal(Int index, Actor target)
  If !IntegrationEnabled()
    Return Fail(-6, "Explicit current-session integration opt-in is required")
  EndIf
  CLAWPhysicsActor helper = SlotAt(index)
  If helper == None || target == None
    Return Fail(-1, "Invalid slot or actor")
  EndIf
  If ActorInOtherSlot(index, target)
    Return Fail(-2, "Actor already assigned or retained by another slot's cleanup ledger")
  EndIf
  If helper.GetActorReference() == target && !_retirementPending[index]
    Return 0
  EndIf
  String expectedRuntime = _runtimeSession
  If _retirementPending[index]
    expectedRuntime = _retirementRuntime[index]
  EndIf
  DisableAutomaticForRuntime(index, expectedRuntime)
  Int cleanup = helper.Cleanup()
  If cleanup == 8 || helper.GetAcceptedLedgerCount() > 0
    Return Fail(-3, "Previous actor cleanup pending; alias has not been cleared or retargeted")
  EndIf
  If !CompleteNativeRetirement(index, helper)
    Return Fail(-6, "Observer retirement context changed; alias and former context retained")
  EndIf
  Revoke(helper)
  helper.Clear()
  If helper.GetReference() != None
    Return Fail(-4, "Alias Clear failed; configure it Optional before integration")
  EndIf
  helper.ForceRefTo(target)
  If helper.GetActorReference() != target
    Return Fail(-4, "Alias assignment was not observed; attachment has not been attempted")
  EndIf
  Return 0
EndFunction

Int Function Release(Int index)
  If _busy
    Return -8
  EndIf
  _busy = True
  Int outcome = ReleaseInternal(index)
  _busy = False
  Return outcome
EndFunction

Int Function ReleaseInternal(Int index)
  CLAWPhysicsActor helper = SlotAt(index)
  If helper == None
    Return Fail(-1, "Invalid slot")
  EndIf
  String expectedRuntime = _runtimeSession
  If _retirementPending[index]
    expectedRuntime = _retirementRuntime[index]
  EndIf
  DisableAutomaticForRuntime(index, expectedRuntime)
  Int cleanup = helper.Cleanup()
  If cleanup == 8 || helper.GetAcceptedLedgerCount() > 0
    Return Fail(-3, "Cleanup pending; alias and ledger retained")
  EndIf
  If !CompleteNativeRetirement(index, helper)
    Return Fail(-6, "Observer retirement context changed; alias and former context retained")
  EndIf
  Revoke(helper)
  helper.Clear()
  If helper.GetReference() != None
    Return Fail(-4, "Alias Clear failed; configure it Optional before integration")
  EndIf
  _populationSlots[index] = False
  Return 0
EndFunction

Int Function Qualify(Int index, Actor expectedActor, Int expectedGeneration, String evidence, Bool provider, Bool exclusiveIndices, Bool staticPose)
  If _busy
    Return -8
  EndIf
  _busy = True
  Int outcome = QualifyInternal(index, expectedActor, expectedGeneration, evidence, provider, exclusiveIndices, staticPose)
  _busy = False
  Return outcome
EndFunction

Int Function QualifyInternal(Int index, Actor expectedActor, Int expectedGeneration, String evidence, Bool provider, Bool exclusiveIndices, Bool staticPose)
  If !IntegrationEnabled()
    Return Fail(-6, "Explicit current-session integration opt-in is required")
  EndIf
  CLAWPhysicsActor helper = SlotAt(index)
  If helper == None || expectedActor == None || ActorInOtherSlot(index, expectedActor)
    Return Fail(-1, "Invalid slot/actor or duplicate actor ownership")
  EndIf
  If _retirementPending[index]
    Return Fail(-3, "Complete the former observer retirement before qualification")
  EndIf
  If !helper.QualifyForActor(expectedActor, expectedGeneration, evidence, provider, exclusiveIndices, staticPose)
    Return Fail(-5, "Qualification rejected: stale actor/generation, empty evidence or helper busy")
  EndIf
  Return 0
EndFunction

Int Function Pulse(Int index, Actor expectedActor)
  If _busy
    Return -8
  EndIf
  _busy = True
  Int outcome = PulseInternal(index, expectedActor)
  _busy = False
  Return outcome
EndFunction

Int Function PulseInternal(Int index, Actor expectedActor)
  If !IntegrationEnabled()
    Return Fail(-6, "Explicit current-session integration opt-in is required")
  EndIf
  CLAWPhysicsActor helper = SlotAt(index)
  If helper == None || expectedActor == None || helper.GetActorReference() != expectedActor
    Return Fail(-1, "Pulse actor no longer matches the alias")
  EndIf
  If _retirementPending[index]
    Return Fail(-3, "Complete the former observer retirement before attachment")
  EndIf
  If ActorInOtherSlot(index, expectedActor)
    Return Fail(-2, "Duplicate actor ownership; pulse refused")
  EndIf
  ; One explicit attempt. No retry queue, all-actor scan or binding/reset guess.
  Return helper.Synchronize()
EndFunction

Int Function PulseMorphs(Int index, Actor expectedActor, Float[] effectiveMorphs, String evidence)
  If _busy
    Return -8
  EndIf
  _busy = True
  Int outcome = PulseMorphsInternal(index, expectedActor, effectiveMorphs, evidence)
  _busy = False
  Return outcome
EndFunction

Int Function PulseMorphsInternal(Int index, Actor expectedActor, Float[] effectiveMorphs, String evidence)
  If !IntegrationEnabled()
    Return Fail(-6, "Explicit current-session integration opt-in is required")
  EndIf
  CLAWPhysicsActor helper = SlotAt(index)
  If helper == None || expectedActor == None || helper.GetActorReference() != expectedActor
    Return Fail(-1, "Morph pulse actor no longer matches the alias")
  EndIf
  If _retirementPending[index]
    Return Fail(-3, "Complete the former observer retirement before attachment")
  EndIf
  If ActorInOtherSlot(index, expectedActor)
    Return Fail(-2, "Duplicate actor ownership; morph pulse refused")
  EndIf
  Return helper.SynchronizeMorphs(expectedActor, effectiveMorphs, evidence)
EndFunction

Bool Function AcknowledgeReset(Int index, Actor previousActor, String resetEvidence, Bool previousContainersDiscarded)
  If _busy || resetEvidence == ""
    Return False
  EndIf
  _busy = True
  CLAWPhysicsActor helper = SlotAt(index)
  Bool accepted = False
  If helper != None
    accepted = helper.AcknowledgeProviderReset(previousActor, previousContainersDiscarded)
  EndIf
  If accepted
    _lastResetEvidence = resetEvidence
  EndIf
  _busy = False
  Return accepted
EndFunction

Bool Function NotifySessionChanged(String expectedRuntime = "")
  ; Capture before any yield. Explicit Begin already rotated native authorization;
  ; load/provider/suspend notifications revoke the old exact session instead.
  String previousRuntime = _runtimeSession
  String retirementRuntime = expectedRuntime
  If expectedRuntime != ""
    If !RuntimeCurrent(expectedRuntime)
      Return False
    EndIf
  Else
    retirementRuntime = CLAWPhysicsNative.EndSession(previousRuntime)
  EndIf
  ; Call on load/new session/provider replacement BEFORE qualifying or pulsing.
  ; Deliberately allowed while busy: in-flight helper sees generation invalidation.
  ; Retains all accepted ledgers. No assumption that native containers survived.
  IntegrationOptIn = False
  _ordinaryRuntime = ""
  _resumePlayer = False
  _ordinaryPlayerBound = False
  _ordinaryPopulationBound = False
  If _populationEnabled
    CLAWPhysicsNative.SetPopulationEnabled(False, _runtimeSession)
  EndIf
  _populationEnabled = False
  _sessionGeneration += 1
  If !Initialize()
    Return False
  EndIf
  Int slot = 0
  While slot < _slotCount
    DisableAutomaticForRuntime(slot, retirementRuntime)
    Revoke(_slots[slot])
    slot += 1
  EndWhile
  Return expectedRuntime == "" || RuntimeCurrent(expectedRuntime)
EndFunction
