untyped

global function AAM_Init
global function AAM_Auto
global function AAM_Start
global function AAM_Stop

struct
{
    bool autoEnabled = true
    bool mapStarted = false
    bool writing = false
    bool autoBusy = false
    bool busy = false
    bool stopping = false
    entity previous = null
    entity previousWeapon = null
    int segment = 0
} file

void function AAM_Init()
{
    if ( GetMapName() == "mp_lobby" )
        return
    AddCallback_OnClientScriptInit( AAM_Attach )
}

void function AAM_Attach( entity player )
{
    thread AAM_AutoLoop( player )
}

void function AAM_Auto( array<string> args = [] )
{
    if ( file.busy )
    {
        printt( "[AA Meter] Wait for Saved before resuming." )
        return
    }
    file.autoEnabled = true
    printt( "[AA Meter] Automatic controller logging enabled." )
}

// Follow the game clock. Skip missed ticks rather than duplicating a view.
float function AAM_NextSample( float elapsed, float due )
{
    float step = 1.0 / 120.0
    return elapsed > due + step ? elapsed : due + step
}

void function AAM_Queue( array<string> rows )
{
    while ( file.writing )
        WaitFrame()
    file.writing = true
    thread AAM_FlushAuto( rows )
}

void function AAM_FlushAuto( array<string> rows )
{
    OnThreadEnd(
        function() : ()
        {
            file.writing = false
        }
    )
    printt( "AAM1|B|auto|test|1" )
    AAM_Write( rows )
}

void function AAM_AutoLoop( entity player )
{
    player.EndSignal( "OnDestroy" )
    OnThreadEnd(
        function() : ()
        {
            file.autoBusy = false
        }
    )
    printt( "[AA Meter] Auto ready. Controller samples go to nslog. Use aam_stop to pause." )
    while ( true )
    {
        if ( !file.autoEnabled || file.busy || GetGameState() != eGameState.Playing ||
             !IsControllerModeActive() )
        {
            wait 0.20
            continue
        }

        // Mark the first active capture in this map VM, once across respawns.
        if ( !file.mapStarted )
        {
            printt( "AAM1|M|start" )
            file.mapStarted = true
        }
        file.autoBusy = true
        file.segment = 0
        file.previous = null
        file.previousWeapon = null
        array<string> rows = []
        float started = Time()
        float due = 0.0
        bool inGap = false
        while ( file.autoEnabled && !file.busy && rows.len() < 512 && GetGameState() == eGameState.Playing )
        {
            float elapsed = Time() - started
            if ( elapsed < 0.0 || elapsed >= 4.0 )
                break
            if ( elapsed + 0.00001 < due )
            {
                WaitFrame()
                continue
            }
            due = AAM_NextSample( elapsed, due )
            try
            {
                string row = AAM_Sample( rows.len(), elapsed )
                // A gap resets the target. One marker is enough to break the window.
                bool gap = !IsValid( file.previous )
                if ( !gap || !inGap )
                    rows.append( row )
                inGap = gap
            }
            catch ( ex )
            {
                rows.append( AAM_Gap( rows.len(), elapsed, "error" ) )
                file.autoEnabled = false
                printt( "[AA Meter] Sample error. Auto paused.", ex )
                break
            }
            WaitFrame()
        }
        if ( rows.len() > 0 )
            AAM_Queue( rows )
        file.autoBusy = false
        WaitFrame()
    }
}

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
    file.autoEnabled = false
    file.busy = true
    file.stopping = false
    thread AAM_Record( effect, phase, groupID )
}

void function AAM_Stop( array<string> args = [] )
{
    file.autoEnabled = false
    if ( file.busy )
        file.stopping = true
    else
        printt( "[AA Meter] Auto paused. Use aam_auto to resume." )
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
    while ( file.autoBusy || file.writing )
        WaitFrame()
    file.segment = 0
    file.previous = null
    file.previousWeapon = null
    array<string> rows = []
    float startTime = Time()
    float due = 0.0
    while ( !file.stopping && rows.len() < 3800 )
    {
        float elapsed = Time() - startTime
        if ( elapsed >= 30.0 || elapsed < 0.0 || GetGameState() != eGameState.Playing )
            break
        if ( elapsed + 0.00001 < due )
        {
            WaitFrame()
            continue
        }
        due = AAM_NextSample( elapsed, due )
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
        WaitFrame()
    }

    // Deferred output keeps console/file logging out of the measurement loop.
    printt( "AAM1|B|" + effect + "|" + phase + "|" + groupID )
    AAM_Write( rows )
    printt( "[AA Meter] Saved to Northstar log. Samples:", rows.len() )
}

void function AAM_Write( array<string> rows )
{
    foreach ( int i, string row in rows )
    {
        printt( row )
        if ( i % 12 == 11 )
            WaitFrame()
    }
    printt( format( "AAM1|E|%d", rows.len() ) )
}
