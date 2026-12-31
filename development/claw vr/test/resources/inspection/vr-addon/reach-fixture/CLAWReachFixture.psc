Scriptname CLAWReachFixture Hidden

Actor Function Place() Global
    Actor player = Game.GetPlayer()
    ActorBase baseForm = Game.GetForm(0x000A2C8E) as ActorBase
    If !baseForm
        Return None
    EndIf
    Actor target = player.PlaceAtMe(baseForm, 1, false, false) as Actor
    If target && target.GetActorBase() == baseForm
        target.SetRestrained(true)
        target.SetActorValue("Aggression", 0.0)
        target.StopCombat()
        Float yaw = player.GetAngleZ()
        target.MoveTo(player, Math.Sin(yaw)*70.0, Math.Cos(yaw)*70.0, 0.0, false)
        target.SetAngle(0.0, 0.0, yaw+180.0)
        Return target
    EndIf
    Return None
EndFunction

Float[] Function Read() Global
    Actor player = Game.GetPlayer()
    Float yaw = player.GetAngleZ()
    Actor target = Game.FindClosestActor(player.X+Math.Sin(yaw)*70.0, player.Y+Math.Cos(yaw)*70.0, player.Z, 58.0)
    If !target || target.GetActorBase() != Game.GetForm(0x000A2C8E) || !target.Is3DLoaded()
        Return None
    EndIf
    Float[] data = new Float[13]
    data[0] = target.GetFormID()
    data[1] = target.X
    data[2] = target.Y
    data[3] = target.Z
    String[] nodes = new String[3]
    nodes[0] = "NPC Head [Head]"
    nodes[1] = "NPC Spine2 [Spn2]"
    nodes[2] = "NPC Pelvis [Pelv]"
    Int i = 0
    While i < 3
        data[4+i*3] = NetImmerse.GetNodeWorldPositionX(target, nodes[i],false)
        data[5+i*3] = NetImmerse.GetNodeWorldPositionY(target, nodes[i],false)
        data[6+i*3] = NetImmerse.GetNodeWorldPositionZ(target, nodes[i],false)
        i += 1
    EndWhile
    Return data
EndFunction
