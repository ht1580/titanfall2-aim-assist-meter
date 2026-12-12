untyped

global function AAM_Start
global function AAM_Stop

struct
{
    bool busy = false
    bool stopping = false
    entity previous = null
    entity previousWeapon = null
    int segment = 0
} file

void function AAM_Start( array<string> args = [] )
{
    if ( file.busy )
    {
        printt( "[AA Meter] Busy. Use aam_stop and wait for Saved." )
        return
    }
    string effect = "rotation"
    string phase = "test"
    string groupID = "1"
    if ( args.len() > 0 )
        effect = args[0]
    if ( args.len() > 1 )
        phase = args[1]
    if ( args.len() > 2 )
        groupID = args[2]
    bool validGroup = false
    foreach ( string digit in ["1","2","3","4","5","6","7","8","9"] )
    {
        if ( digit == groupID )
            validGroup = true
    }
    if ( args.len() > 3 || !validGroup ||
         (effect != "rotation" && effect != "slowdown" && effect != "ads") ||
         (phase != "off" && phase != "stock" && phase != "test") )
    {
        printt( "[AA Meter] aam_start [rotation|slowdown|ads] [test|off|stock] [1-9]" )
        return
    }
    if ( GetMapName() == "mp_lobby" || GetGameState() != eGameState.Playing )
    {
        printt( "[AA Meter] Start during active play in a controlled session." )
        return
    }
    file.busy = true
    file.stopping = false
    file.segment = 0
    file.previous = null
    file.previousWeapon = null
    thread AAM_Record( effect, phase, groupID )
}

void function AAM_Stop( array<string> args = [] )
{
    if ( file.busy )
        file.stopping = true
    else
        printt( "[AA Meter] No recording in progress." )
}

string function AAM_Gap( int index, float elapsed, string reason )
{
    file.previous = null
    return format( "AAM1|G|%d|%.5f|%s", index, elapsed, reason )
}

string function AAM_Sample( int index, float elapsed )
{
    // Keep time and continuity markers only outside controller mode.
    if ( !IsControllerModeActive() )
        return AAM_Gap( index, elapsed, "controller" )

    entity player = GetLocalClientPlayer()
    if ( !IsValid( player ) || player != GetLocalViewPlayer() || !IsAlive( player ) ||
         player.IsTitan() || player.IsPhaseShifted() || IsPrivateMatchSpectator( player ) )
        return AAM_Gap( index, elapsed, "player" )
    entity weapon = player.GetActiveWeapon()
    if ( !IsValid( weapon ) )
        return AAM_Gap( index, elapsed, "weapon" )

    vector eye = player.EyePosition()
    vector forward = player.GetViewVector()
    int team = player.GetTeam()
    array<entity> objects = GetPlayerArrayOfEnemies( team )
    objects.extend( GetNPCArrayOfEnemies( team ) )
    array<entity> ignore = [player]
    entity subject = null
    vector center
    float distance = 0.0
    bool blocked = false
    // Do not guess a target if two visible subjects overlap the measurement area.
    foreach ( entity other in objects )
    {
        if ( !IsValid( other ) || !IsAlive( other ) || other.IsPhaseShifted() || IsCloaked( other ) )
            continue
        vector point = other.GetWorldSpaceCenter()
        vector offset = point - eye
        float length = Length( offset )
        if ( length < 1.0 || DotProduct( forward, offset ) < 0.99026807 * length )
            continue
        TraceResults trace = TraceLine( eye, point, ignore, TRACE_MASK_SHOT, TRACE_COLLISION_GROUP_NONE )
        if ( trace.hitEnt != other && trace.fraction < 0.999 )
        {
            blocked = true
            continue
        }
        if ( IsValid( subject ) )
            return AAM_Gap( index, elapsed, "crowd" )
        subject = other
        center = point
        distance = length
    }
    if ( !IsValid( subject ) )
        return AAM_Gap( index, elapsed, blocked ? "occluded" : "target" )

    if ( !IsValid( file.previous ) || subject != file.previous ||
         !IsValid( file.previousWeapon ) || weapon != file.previousWeapon )
    {
        file.segment++
        file.previous = subject
        file.previousWeapon = weapon
    }
    string kind = subject.IsTitan() ? "titan" : (subject.IsPlayer() ? "pilot" : "npc")
    vector view = VectorToAngles( forward )
    vector bearing = VectorToAngles( center - eye )
    float errorYaw = AngleNormalize( bearing.y - view.y )
    float errorPitch = AngleNormalize( bearing.x - view.x )
    int attack = player.IsInputCommandHeld( IN_ATTACK ) ? 1 : 0
    string header = format( "AAM1|F|%d|%.5f|%d|%s|%s|%d|%d|%.5f",
        index, elapsed, file.segment, weapon.GetWeaponClassName(), kind, 1, attack,
        clamp( player.GetZoomFrac(), 0.0, 1.0 ) )
    string sticks = format( "|%.5f|%.5f|%.5f|%.5f",
        InputGetAxis( ANALOG_RIGHT_X ), InputGetAxis( ANALOG_RIGHT_Y ),
        InputGetAxis( ANALOG_LEFT_X ), InputGetAxis( ANALOG_LEFT_Y ) )
    return header + sticks + format( "|%.6f|%.6f|%.6f|%.6f|%.3f",
        view.y, AngleNormalize( view.x ), errorYaw, errorPitch, distance )
}

void function AAM_Record( string effect, string phase, string groupID )
{
    OnThreadEnd(
        function() : ()
        {
            file.busy = false
            file.previous = null
            file.previousWeapon = null
        }
    )
    printt( "[AA Meter] Starts in 2 s. Close console and use controller only. Label only. No settings changed." )
    wait 2.0
    array<string> rows = []
    float startTime = Time()
    while ( !file.stopping && rows.len() < 1500 )
    {
        float elapsed = Time() - startTime
        if ( elapsed >= 30.0 || elapsed < 0.0 || GetGameState() != eGameState.Playing )
            break
        try
        {
            rows.append( AAM_Sample( rows.len(), elapsed ) )
        }
        catch ( ex )
        {
            rows.append( AAM_Gap( rows.len(), elapsed, "error" ) )
            printt( "[AA Meter] Sample error. Stopping.", ex )
            break
        }
        wait 0.020
    }

    // Deferred output keeps console/file logging out of the measurement loop.
    printt( "AAM1|B|" + effect + "|" + phase + "|" + groupID )
    foreach ( int i, string row in rows )
    {
        printt( row )
        if ( i % 10 == 9 )
            WaitFrame()
    }
    printt( format( "AAM1|E|%d", rows.len() ) )
    printt( "[AA Meter] Saved to Northstar log. Samples:", rows.len() )
}
