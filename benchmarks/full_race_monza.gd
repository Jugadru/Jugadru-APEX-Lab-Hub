extends SceneTree
# External candidate harness for a disposable checkout of game SHA 9869ca56399803bf062a5b19940d9968091e7535.
# Drive the actual main scene, never call RaceEngine.step or replace its scheduler.
const Fixture = preload("res://tests/motion_fixture_09173.gd")
const Codec = preload("res://scripts/core/race_state_codec_0660.gd")
const MAX_FRAMES := 500000
const MAX_TICKS := 100000
const MAX_WALL_USEC := 3600000000
const OUTPUT := "user://apex_full_race_monza.json"
var host
var active := false
var render := false
var frame_rows: Array = []
var previous_usec: int = 0
var overflow := false
var first_tick: int = -1

func _initialize() -> void:
	call_deferred("run")

func fail(reason: String) -> void:
	active = false
	printerr("APEX_FULL_RACE_BLOCKED ", reason)
	quit(2)

func post_draw() -> void:
	if not active: return
	var now := Time.get_ticks_usec()
	var tick: int = host.replay_session.tick
	if first_tick < 0: first_tick = tick
	if previous_usec > 0:
		if frame_rows.size() >= MAX_FRAMES:
			overflow = true
			active = false
			return
		var draws: int = RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_DRAW_CALLS_IN_FRAME)
		frame_rows.append([now-previous_usec,tick,draws])
	previous_usec = now

func run() -> void:
	var mode := OS.get_environment("APEX_FULL_RACE_MODE")
	if mode not in ["headless","render"] or OS.get_environment("APEX_FULL_RACE_APPROVED") != "1":
		fail("explicit operator mode and approval required")
		return
	render = mode == "render"
	if render == (DisplayServer.get_name().to_lower() == "headless") or FileAccess.file_exists(OUTPUT):
		fail("wrong display or existing report")
		return
	var version := Engine.get_version_info()
	if int(version.major) != 4 or int(version.minor) != 7 or int(version.patch) != 2:
		fail("Godot 4.7.2 required")
		return
	host = load("res://scenes/main.tscn").instantiate()
	root.add_child(host)
	for i in range(5): await process_frame
	host.set_process(false)
	Fixture.configure(host,"stock",660)
	var found := false
	for i in range(host.season_tracks.size()):
		if str(host.season_tracks[i].code) == "ITA":
			host.selected_track_index = i
			found = true
			break
	if not found:
		fail("Monza not found")
		return
	host.replay_recording_enabled = true
	host._start_race()
	if not Fixture.matches(host,"stock",660) or host.race.lap_count != 53 or host.replay_session == null:
		fail("fixture mismatch")
		return
	host._change_speed(5)
	host._change_visual_setting(2)
	var session = host.replay_session
	var player: Array = host.race.player_cars()
	var compound: String = host.race.available_pit_compounds()[0]
	for car in player:
		if not session.enqueue("order_pit",[int(car.id),compound],3):
			fail("command enqueue failed")
			return
	var initial_hash: String = Codec.sporting_hash(host.race,session.policy)
	var command_hash: String = JSON.stringify(session.commands).sha256_text()
	for i in range(5): await process_frame
	if host.render_mode != 1 or not host.world_container.is_visible_in_tree() or (render and root.size != Vector2i(1920,1080)):
		fail("3D or exact viewport unavailable")
		return
	if render: RenderingServer.frame_post_draw.connect(post_draw)
	var start := Time.get_ticks_usec()
	active = render
	host.race.running = true
	host.set_process(true)
	while not host.race.finished:
		await process_frame
		if Time.get_ticks_usec()-start > MAX_WALL_USEC or session.tick >= MAX_TICKS or overflow or not session.error.is_empty():
			fail("bounded window or replay failure")
			return
		if host.replay_session != session or host.render_mode != 1 or not host.world_container.is_visible_in_tree() or host.sim_speed != 32.0 or not host.game_root.visible:
			fail("presentation or session changed")
			return
		if not host.race.running and not host.race.finished:
			fail("race stopped prematurely")
			return
		if render and root.size != Vector2i(1920,1080):
			fail("viewport changed")
			return
	active = false
	var elapsed := Time.get_ticks_usec()-start
	host.set_process(false)
	if session.hashes.size() != session.tick or session.tick == 0:
		fail("incomplete hash sequence")
		return
	var final_hash: String = Codec.sporting_hash(host.race,session.policy)
	var hashes: Array = Array(session.hashes)
	var report := {"schema":1,"mode":mode,"track":"ITA","laps":53,"seed":660,"fixture":"stock_ui_v1",
		"speed_requested":32,"explicit_3d":true,"finished":host.race.finished,"ticks":session.tick,
		"initial_hash":initial_hash,"command_hash":command_hash,"last_hash":hashes[-1],"final_state_hash":final_hash,
		"hashes":hashes,"elapsed_usec":elapsed,"frames":frame_rows,"first_draw_tick":first_tick,
		"viewport":[root.size.x,root.size.y],"world_viewport":[host.world_viewport.size.x,host.world_viewport.size.y],
		"godot_version":[version.major,version.minor,version.patch],"display":DisplayServer.get_name(),
		"renderer":RenderingServer.get_current_rendering_method(),"adapter":RenderingServer.get_video_adapter_name(),
		"vendor":RenderingServer.get_video_adapter_vendor()}
	var out := FileAccess.open(OUTPUT,FileAccess.WRITE)
	if out == null:
		fail("report write failed")
		return
	out.store_string(JSON.stringify(report))
	out.close()
	print("APEX_FULL_RACE_RECORDED ",session.tick," ",hashes[-1])
	quit(0)
