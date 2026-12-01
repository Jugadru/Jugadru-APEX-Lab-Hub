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
var memory_samples: Array = []
var next_memory_usec: int = 0
var race_start_usec: int = 0
var sync_checked: int = 0
var sync_mismatches: int = 0
var world_draw_frames: int = 0
var process_start_ticks: int = -1
var race_start_uptime_ms: int = -1

func proc_start_ticks() -> int:
	var file := FileAccess.open("/proc/self/stat",FileAccess.READ)
	if file == null: return -1
	var line := file.get_line()
	var fields := line.substr(line.rfind(")")+2).split(" ",false)
	return int(fields[19]) if fields.size()>19 and fields[19].is_valid_int() else -1

func uptime_ms() -> int:
	var file := FileAccess.open("/proc/uptime",FileAccess.READ)
	if file == null: return -1
	var fields := file.get_line().split(" ",false)
	return int(round(float(fields[0])*1000.0)) if fields.size()>0 and fields[0].is_valid_float() else -1

func memory_sample(now: int) -> void:
	if memory_samples.size() >= 3602: return
	var file := FileAccess.open("/proc/self/status",FileAccess.READ)
	var rss := -1
	var hwm := -1
	if file != null:
		for i in range(512):
			if file.eof_reached(): break
			var line := file.get_line()
			if line.begins_with("VmRSS:") or line.begins_with("VmHWM:"):
				var fields := line.replace("\t"," ").split(" ",false)
				if fields.size()==3 and fields[1].is_valid_int() and fields[2]=="kB":
					if fields[0]=="VmRSS:": rss=int(fields[1])
					else: hwm=int(fields[1])
	memory_samples.append({"elapsed_usec":now-race_start_usec,"rss_kib":rss,"hwm_kib":hwm,
		"engine_video_memory_bytes":RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_VIDEO_MEM_USED)})
	next_memory_usec=now+1000000

func sync_sample(tick: int) -> void:
	if tick<1: return
	sync_checked+=1
	var ok: bool = host.presentation_race==host.race and host.presented_3d_active and host.presented_3d_revision==host.presentation.revision
	var completed: Dictionary = host.presentation.completed_targets
	var live: Dictionary = host.world_view.live_cars
	ok = ok and completed.size()==host.race.cars.size() and live.size()==host.race.cars.size()
	for car in host.race.cars:
		var id: int = int(car.id)
		if not completed.has(id) or not live.has(id):
			ok=false
			continue
		var target: Dictionary = completed[id]
		ok = ok and float(target.progress)==float(car.progress) and target.lane==car.get("race_lane") and str(target.stage)==str(car.get("pit_stage","none")) and bool(target.finished)==bool(car.get("finished",false))
	if not ok: sync_mismatches+=1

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
	sync_sample(tick)
	if host.world_viewport.get_render_info(Viewport.RENDER_INFO_TYPE_VISIBLE,Viewport.RENDER_INFO_DRAW_CALLS_IN_FRAME)>0:
		world_draw_frames+=1
	if now>=next_memory_usec: memory_sample(now)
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
	var render_smoke := mode == "render_smoke"
	var smoke := mode == "smoke" or render_smoke
	if mode not in ["headless","render","smoke","render_smoke"] or OS.get_environment("APEX_FULL_RACE_APPROVED") != "1":
		fail("explicit operator mode and approval required")
		return
	render = mode == "render" or render_smoke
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
	if render_smoke:
		var adapter_lower := RenderingServer.get_video_adapter_name().to_lower()
		if RenderingServer.get_current_rendering_method()!="forward_plus" or not ("llvmpipe" in adapter_lower or "lavapipe" in adapter_lower):
			fail("software Forward+ renderer not confirmed")
			return
	if render: RenderingServer.frame_post_draw.connect(post_draw)
	process_start_ticks=proc_start_ticks()
	race_start_uptime_ms=uptime_ms()
	var start := Time.get_ticks_usec()
	race_start_usec=start
	next_memory_usec=start
	memory_sample(start)
	active = render
	host.race.running = true
	host.set_process(true)
	while not host.race.finished:
		await process_frame
		if not render and Time.get_ticks_usec()>=next_memory_usec: memory_sample(Time.get_ticks_usec())
		if Time.get_ticks_usec()-start > MAX_WALL_USEC or session.tick >= MAX_TICKS or overflow or not session.error.is_empty():
			fail("bounded window or replay failure")
			return
		if host.replay_session != session or host.render_mode != 1 or not host.world_container.is_visible_in_tree() or host.sim_speed != 32.0 or not host.game_root.visible:
			# Preserve all five original guards; record the first failing state only.
			printerr("APEX_FULL_RACE_PRESENTATION_DIAGNOSTIC ",JSON.stringify({
				"expected_tick":session.tick,"elapsed_usec":Time.get_ticks_usec()-start,
				"same_session":host.replay_session==session,
				"session_tick":host.replay_session.tick if host.replay_session!=null else -1,
				"render_mode":host.render_mode,"visual_setting":host.visual_setting,
				"world_visible":host.world_container.is_visible_in_tree(),
				"world_local_visible":host.world_container.visible,
				"sim_speed":host.sim_speed,"game_visible":host.game_root.visible,
				"game_visible_in_tree":host.game_root.is_visible_in_tree(),
				"visual_picker":host.visual_picker.selected if host.visual_picker!=null else -1,
				"speed_picker":host.speed_picker.selected if host.speed_picker!=null else -1,
				"viewport":[root.size.x,root.size.y],"window_focused":root.has_focus(),
				"running":host.race.running,"finished":host.race.finished,
				"draw_intervals":frame_rows.size(),"sync_checked":sync_checked,
				"sync_mismatches":sync_mismatches}))
			fail("presentation or session changed")
			return
		if not host.race.running and not host.race.finished:
			fail("race stopped prematurely")
			return
		if render and root.size != Vector2i(1920,1080):
			fail("viewport changed")
			return
		if smoke:
			if Time.get_ticks_usec()-start > (90000000 if render_smoke else 30000000) or (render_smoke and session.tick>128):
				fail("native smoke deadline or tick bound")
				return
			if session.tick >= 8 and (not render_smoke or frame_rows.size()>=3):
				host.set_process(false)
				if host.race.finished or session.hashes.size()!=session.tick or session.cursor!=2 or session.commands.size()!=2:
					fail("native smoke sporting trace or command coverage")
					return
				active=false
				if not render_smoke: sync_sample(session.tick)
				var ended_smoke := Time.get_ticks_usec()
				memory_sample(ended_smoke)
				var sample: Dictionary = memory_samples[-1]
				if sync_checked<1 or (not render_smoke and sync_checked!=1) or sync_mismatches!=0 or process_start_ticks<=0 or race_start_uptime_ms<0 or int(sample.rss_kib)<=0 or int(sample.hwm_kib)<int(sample.rss_kib):
					fail("native smoke presentation handoff or process counters")
					return
				if render_smoke:
					if world_draw_frames!=frame_rows.size()+1:
						fail("software world viewport draw coverage")
						return
					for row in frame_rows:
						if int(row[0])<=0 or int(row[2])<=0:
							fail("software frame counters")
							return
				# The short smoke never writes a full race receipt.
				var marker := "APEX_FULL_RACE_RENDER_SMOKE_PASS " if render_smoke else "APEX_FULL_RACE_NATIVE_SMOKE_PASS "
				print(marker,JSON.stringify({"ticks":session.tick,"cars":host.race.cars.size(),"laps":host.race.lap_count,"commands_consumed":session.cursor,"hashes":session.hashes.size(),"handoff_checked":true,"rss_observed":true,"full_race":false,"physical_gpu":false,
					"initial_hash":initial_hash,"command_hash":command_hash,"prefix_hashes":Array(session.hashes).slice(0,8),
					"frame_intervals":frame_rows.size(),"world_draw_frames":world_draw_frames,"sync_checked":sync_checked,"sync_mismatches":sync_mismatches,
					"renderer":RenderingServer.get_current_rendering_method(),"adapter":RenderingServer.get_video_adapter_name(),"viewport":[root.size.x,root.size.y]}))
				quit(0)
				return
	active = false
	var ended := Time.get_ticks_usec()
	var elapsed := ended-start
	if memory_samples[-1].elapsed_usec != elapsed: memory_sample(ended)
	var end_uptime_ms := uptime_ms()
	host.set_process(false)
	if session.hashes.size() != session.tick or session.tick == 0:
		fail("incomplete hash sequence")
		return
	# RaceEngine can terminate when every car retires; that is not a 53-lap benchmark.
	var actual_finishers := 0
	var full_distance_finishers := 0
	var max_completed_laps := 0
	for car in host.race.cars:
		if bool(car.get("finished",false)) and float(car.get("finish_time",-1.0))>=0.0 and not bool(car.get("classified_no_finish",false)) and not bool(car.get("fuel_dnf_0701",false)):
			actual_finishers+=1
			var completed_laps: int = int(car.get("finish_laps",0))
			max_completed_laps=maxi(max_completed_laps,completed_laps)
			if completed_laps>=53: full_distance_finishers+=1
	if host.race.cars.size()!=24 or not host.race.finish_results_validated or host.race.first_finish_at<0.0 or full_distance_finishers<1 or session.cursor!=2 or session.commands.size()!=2:
		fail("full-distance finish or classification missing")
		return
	var final_hash: String = Codec.sporting_hash(host.race,session.policy)
	var hashes: Array = Array(session.hashes)
	var report := {"schema":2,"mode":mode,"track":"ITA","laps":53,"seed":660,"fixture":"stock_ui_v1",
		"speed_requested":32,"explicit_3d":true,"finished":host.race.finished,"ticks":session.tick,
		"initial_hash":initial_hash,"command_hash":command_hash,"last_hash":hashes[-1],"final_state_hash":final_hash,
		"hashes":hashes,"elapsed_usec":elapsed,"frames":frame_rows,"first_draw_tick":first_tick,
		"viewport":[root.size.x,root.size.y],"world_viewport":[host.world_viewport.size.x,host.world_viewport.size.y],
		"godot_version":[version.major,version.minor,version.patch],"display":DisplayServer.get_name(),
		"renderer":RenderingServer.get_current_rendering_method(),"adapter":RenderingServer.get_video_adapter_name(),
		"vendor":RenderingServer.get_video_adapter_vendor(),
		"telemetry":{"pid":OS.get_process_id(),"start_ticks":process_start_ticks,"start_uptime_ms":race_start_uptime_ms,
			"end_uptime_ms":end_uptime_ms,"memory_samples":memory_samples,"sync_checked":sync_checked,
			"sync_mismatches":sync_mismatches,"world_draw_frames":world_draw_frames}}
	var out := FileAccess.open(OUTPUT,FileAccess.WRITE)
	if out == null:
		fail("report write failed")
		return
	out.store_string(JSON.stringify(report))
	out.close()
	print("APEX_FULL_RACE_FINISH ",JSON.stringify({"cars":host.race.cars.size(),"actual_finishers":actual_finishers,"full_distance_finishers":full_distance_finishers,"max_completed_laps":max_completed_laps,"classification_validated":true,"commands_consumed":session.cursor,"ticks":session.tick,"last_hash":hashes[-1]}))
	print("APEX_FULL_RACE_RECORDED ",session.tick," ",hashes[-1])
	quit(0)
