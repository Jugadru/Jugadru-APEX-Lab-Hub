extends SceneTree
# Bounded paired probe for exact unified game SHA 17b927fce7c694c8e9d6c5d0c6c9cae9a94295e0.
# Never generates a full-race receipt. Operator verifies source/runtime provenance.
# Drive the actual main scene, never call RaceEngine.step or replace its scheduler.
const Fixture = preload("res://tests/motion_fixture_09173.gd")
const Codec = preload("res://scripts/core/race_state_codec_0660.gd")
const MAX_FRAMES := 500000
const MAX_TICKS := 3016
const MAX_WALL_USEC := 300000000
const OUTPUT := "user://apex_audit_seek_prefix_integrated_047.json"
const PositionSegments047 = preload("res://scripts/core/race_position_segments_047.gd")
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
var zero_tick_draws: int = 0
var process_start_ticks: int = -1
var race_start_uptime_ms: int = -1
# Separate explicit warm-render experiment; original cold window remains unchanged.
var warming := false
var warmup_draws: int = 0
var warmup_first_usec: int = -1
var warmup_last_usec: int = -1
var first_race_draw_usec: int = -1
var grid_prepare := false
var grid_ready_usec: int = -1
var warmup_start_clock: int = 0
var grid_prepared_models: int = 0
var grid_initial_models: int = -1
var grid_draw_intervals: Array = []
var grid_previous_draw_usec: int = -1

func grid_ready() -> bool:
	return host.presentation_race==host.race and host.presented_3d_active and host.presented_3d_revision==host.presentation.revision and host.world_view.live_cars.size()==24 and host.world_view.marker_cache.size()==24 and host.presentation.completed_targets.size()==24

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
	if warming:
		if host.replay_session.tick == 0 and host.world_viewport.get_render_info(Viewport.RENDER_INFO_TYPE_VISIBLE,Viewport.RENDER_INFO_DRAW_CALLS_IN_FRAME)>0 and (not grid_prepare or grid_ready()):
			var sample_usec := Time.get_ticks_usec()
			if grid_prepare:
				if grid_ready_usec<0: grid_ready_usec=sample_usec-warmup_start_clock
				if grid_previous_draw_usec>=0: grid_draw_intervals.append(sample_usec-grid_previous_draw_usec)
				grid_previous_draw_usec=sample_usec
				grid_prepared_models=host.world_view.live_cars.size()
			if warmup_first_usec < 0: warmup_first_usec=sample_usec
			warmup_last_usec=sample_usec
			warmup_draws+=1
		else:
			warmup_draws=0
			if grid_prepare:
				warmup_first_usec=-1
				warmup_last_usec=-1
				grid_previous_draw_usec=-1
				grid_draw_intervals.clear()
		return
	if not active: return
	var now := Time.get_ticks_usec()
	var tick: int = host.replay_session.tick
	if tick==0: zero_tick_draws+=1
	sync_sample(tick)
	if host.world_viewport.get_render_info(Viewport.RENDER_INFO_TYPE_VISIBLE,Viewport.RENDER_INFO_DRAW_CALLS_IN_FRAME)>0:
		world_draw_frames+=1
	if now>=next_memory_usec: memory_sample(now)
	if first_tick < 0:
		first_tick = tick
		first_race_draw_usec=now
	if previous_usec > 0:
		if frame_rows.size() >= MAX_FRAMES:
			overflow = true
			active = false
			return
		var draws: int = RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_DRAW_CALLS_IN_FRAME)
		frame_rows.append([now-previous_usec,tick,draws])
	previous_usec = now

func run() -> void:
	var mode := OS.get_environment("APEX_RECOVERY_PROBE_MODE")
	var variant := OS.get_environment("APEX_RECOVERY_PROBE_VARIANT")
	var limit_text := OS.get_environment("APEX_RECOVERY_PROBE_TICKS")
	if mode not in ["headless","render"] or variant not in ["control","segmented"] or limit_text not in ["640","3000"] or OS.get_environment("APEX_RECOVERY_PROBE_APPROVED")!="1":
		fail("explicit bounded probe mode, variant, ticks and approval required")
		return
	var warm_requested := OS.get_environment("APEX_RECOVERY_PROBE_WARM_RENDER") == "1"
	grid_prepare=OS.get_environment("APEX_RECOVERY_PROBE_GRID_PREPARE")=="1"
	if grid_prepare and (not warm_requested or mode!="render"):
		fail("grid prepare requires warm render")
		return
	if warm_requested and mode!="render":
		fail("warm render requires graphical mode")
		return
	var limit: int=int(limit_text)
	if mode!="headless" or variant!="segmented" or limit!=3000 or warm_requested or grid_prepare:
		fail("audit seek prefix comparison requires headless segmented 3000")
		return
	render=mode=="render"
	if render == (DisplayServer.get_name().to_lower() == "headless") or FileAccess.file_exists(OUTPUT):
		fail("wrong display or existing report")
		return
	var version := Engine.get_version_info()
	if int(version.major)!=4 or int(version.minor)!=7 or int(version.patch)!=2 or not str(version.hash).begins_with("ed1daf0bf"):
		fail("Godot 4.7.2 required")
		return
	var prepare_start_usec := Time.get_ticks_usec()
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
	if session.experimental_position_segments or not session.enable_catalog_geometry_047():
		fail("default or canonical opt-in")
		return
	session.experimental_position_segments=variant=="segmented"
	var profile_digest: String=Codec.digest(host.race.racing_line_profile)
	if profile_digest!="19973693316d3a3f131efcb3ca57cd46ec6b68d9dfb616a3245572c45c969429":
		fail("canonical profile digest")
		return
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
	var warmup_start_usec: int=0
	var warmup_end_usec: int=0
	if warm_requested:
		host.set_process(false)
		warmup_start_usec=Time.get_ticks_usec()
		warmup_start_clock=warmup_start_usec
		if grid_prepare:
			if host.race.running or session.tick!=0:
				fail("grid requires paused initial race")
				return
			grid_initial_models=host.world_view.live_cars.size()
			# Normal presentation path; no manual step or simulated warmup ticks.
			host.set_process(true)
		warming=true
		while warmup_draws<3:
			await process_frame
			if Time.get_ticks_usec()-warmup_start_usec>30000000 or session.tick!=0 or host.replay_session!=session or root.size!=Vector2i(1920,1080) or host.render_mode!=1 or not host.world_container.is_visible_in_tree():
				warming=false
				fail("warm render preparation failed")
				return
		warming=false
		if grid_prepare:
			host.set_process(false)
			if host.race.running or not grid_ready() or grid_prepared_models!=24 or grid_ready_usec<0:
				fail("grid not ready")
				return
		warmup_end_usec=Time.get_ticks_usec()
		if session.tick!=0 or Codec.sporting_hash(host.race,session.policy)!=initial_hash or JSON.stringify(session.commands).sha256_text()!=command_hash:
			fail("warm render changed initial state")
			return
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
		if session.tick>=limit:
			host.set_process(false)
			active=false
			var elapsed: int=Time.get_ticks_usec()-start
			if memory_samples[-1].elapsed_usec!=elapsed: memory_sample(start+elapsed)
			var end_uptime_ms: int=uptime_ms()
			if host.race.finished or session.tick!=limit or session.hashes.size()!=session.tick or session.cursor!=2 or session.commands.size()!=2 or host.race.cars.size()!=24:
				fail("bounded trace coverage")
				return
			if not render: sync_sample(session.tick)
			if sync_checked<1 or sync_mismatches!=0 or process_start_ticks<=0 or race_start_uptime_ms<0:
				fail("handoff or process counters")
				return
			if render and (frame_rows.is_empty() or world_draw_frames!=frame_rows.size()+1 or sync_checked+zero_tick_draws!=world_draw_frames):
				fail("render coverage")
				return
			for row in frame_rows:
				if int(row[0])<=0 or int(row[2])<=0:
					fail("frame counters")
					return
			var anchors: Array=[]
			var packed_bytes: int=0
			var segmented_count: int=0
			for cp in session.checkpoints:
				anchors.append(int(cp.tick))
				if int(cp.tick)>0:
					if not cp.get("packed_state") is PackedByteArray:
						fail("packed representation")
						return
					packed_bytes+=cp.packed_state.size()
					if cp.has("position_segment_schema"):segmented_count+=1
			if (variant=="segmented" and segmented_count!=anchors.size()-1) or (variant=="control" and segmented_count!=0):
				fail("unexpected checkpoint representation")
				return
			if segmented_count>0:
				for chunk in session.checkpoints[-1].position_chunks:
					packed_bytes+=chunk.packed.size()
			var archive_start: int=Time.get_ticks_usec()
			var archive: Dictionary=session.export_data()
			var archive_us: int=Time.get_ticks_usec()-archive_start
			if archive.get("format")!=session.GEOMETRY_ARCHIVE_FORMAT_047 or archive.get("geometry_profile_sha256")!=profile_digest:
				fail("archive identity")
				return
			var archive_digest: String=Codec.digest(archive)
			var attribution: Dictionary=measure_prefix(session,archive,archive_digest)
			if attribution.is_empty():
				fail("audit seek prefix integrated equality")
				return
			var seek_rows: Array=[]
			var report: Dictionary={"schema":1,"kind":"APEX_AUDIT_SEEK_PREFIX_INTEGRATED_047","expected_game_sha":"17b927fce7c694c8e9d6c5d0c6c9cae9a94295e0","mode":mode,"variant":variant,"limit":limit,"ticks":session.tick,"track":"ITA","laps":53,"seed":660,"fixture":"stock_ui_v1","speed_requested":32,"initial_hash":initial_hash,"command_hash":command_hash,"geometry_sha256":profile_digest,"hashes":Array(session.hashes),"elapsed_usec":elapsed,"frames":frame_rows,"first_draw_tick":first_tick,"anchors":anchors,"compressed_payload_bytes":packed_bytes,"segmented_checkpoints":segmented_count,"archive_sha256":archive_digest,"archive_export_usec":archive_us,"seek_rows":seek_rows,"godot_hash":str(version.hash),"display":DisplayServer.get_name(),"renderer":RenderingServer.get_current_rendering_method(),"adapter":RenderingServer.get_video_adapter_name(),"vendor":RenderingServer.get_video_adapter_vendor(),"viewport":[root.size.x,root.size.y],"world_viewport":[host.world_viewport.size.x,host.world_viewport.size.y],"memory_samples":memory_samples,"pid":OS.get_process_id(),"start_ticks":process_start_ticks,"start_uptime_ms":race_start_uptime_ms,"end_uptime_ms":end_uptime_ms,"zero_tick_draws":zero_tick_draws,"sync_checked":sync_checked,"sync_mismatches":sync_mismatches,"world_draw_frames":world_draw_frames,"full_race":false,"physical_gpu_independently_verified":false}
			if warm_requested:
				report["schema"]=2
				report["warm_render"]={"setup_usec":warmup_start_usec-prepare_start_usec,"warmup_usec":warmup_end_usec-warmup_start_usec,"warmup_draws":warmup_draws,"warmup_first_draw_usec":warmup_first_usec-warmup_start_usec,"warmup_last_draw_usec":warmup_last_usec-warmup_start_usec,"first_draw_usec":first_race_draw_usec-start,"last_draw_usec":previous_usec-start,"prepare_to_end_usec":start+elapsed-prepare_start_usec}
			if grid_prepare:
				report["grid_prepare"]={"initial_models":grid_initial_models,"prepared_models":grid_prepared_models,"ready_usec":grid_ready_usec,"draw_intervals_usec":grid_draw_intervals,"sporting_tick":0,"initial_state_verified":true}
			report["prefix_comparison"]=attribution
			var out:=FileAccess.open(OUTPUT,FileAccess.WRITE)
			if out==null:
				fail("report write")
				return
			out.store_string(JSON.stringify(report))
			out.close()
			print("APEX_AUDIT_SEEK_PREFIX_INTEGRATED_OBSERVED ",JSON.stringify({"ticks":session.tick,"mode":mode,"variant":variant,"full_race":false}))
			quit(0)
			return
	fail("race ended before bounded probe")

# One recording, two isolated viewers, no modifications to permanent anchors.
# Compare actual seek() calls; all equality verification is outside the timers.
func measure_prefix(session, archive: Dictionary, archive_digest: String) -> Dictionary:
	if archive_digest!="d06c73b745fe0ff17a0f69da0b00eb5a710b1456cc1a143a5ae5330c7239c975":
		return {}
	var started: int=Time.get_ticks_usec()
	var original: String=Codec.digest(session.checkpoints)
	var reference: PackedByteArray=var_to_bytes(archive)
	var viewers: Array=[session.get_script().new(),session.get_script().new()]
	for viewer in viewers:
		if viewer.experimental_seek_prefix_cache or not viewer.load_live_session(session) or not viewer.racecraft_audit_enabled:
			return {}
		viewer.experimental_hot_seek_encoding=true
		viewer.experimental_export_decode_reuse=true
	viewers[1].experimental_seek_prefix_cache=true
	var targets: Array=[3000,599,450,121,1199,1050,1199]
	var orders: Array=[[1,0],[0,1],[1,0],[0,1],[1,0],[0,1],[0,1]]
	var phases: Array=["permanent","build","hit","short","build","hit","hot"]
	var expected_hits: Array=[0,0,1,1,1,2,2]
	var expected_origins: Array=[[],[0],[0],[0],[0,600],[0,600],[0,600]]
	var rows: Array=[]
	for index in range(targets.size()):
		var target: int=targets[index]
		var order: Array=orders[index]
		var times: Array=[0,0]
		for arm in order:
			var viewer=viewers[arm]
			var start: int=Time.get_ticks_usec()
			var ok: bool=viewer.seek(target)
			times[arm]=Time.get_ticks_usec()-start
			if not ok or times[arm]<=0 or viewer.tick!=target or viewer.first_divergence>=0 or Codec.sporting_hash(viewer.race,viewer.policy)!=session.hashes[target-1]:
				return {}
		var control=viewers[0]
		var candidate=viewers[1]
		var state: PackedByteArray=var_to_bytes(Codec.capture(control.race))
		var audit: PackedByteArray=var_to_bytes(control._hot_audit_snapshot())
		if state!=var_to_bytes(Codec.capture(candidate.race)) or audit!=var_to_bytes(candidate._hot_audit_snapshot()) or var_to_bytes(control.policy)!=var_to_bytes(candidate.policy) or var_to_bytes(control.hot_seek_checkpoints)!=var_to_bytes(candidate.hot_seek_checkpoints):
			return {}
		if control.seek_prefix_hits!=0 or not control._seek_prefix_entries.is_empty() or candidate.seek_prefix_hits!=expected_hits[index]:
			return {}
		var payload: int=0
		var origins: Array=[]
		for entry in candidate._seek_prefix_entries:
			var raw: PackedByteArray=entry.bytes
			payload+=raw.size()
			origins.append(int(entry.origin))
			if PositionSegments047.digest(raw)!=entry.sha256 or int(entry.tick)!=int(entry.origin)+300:
				return {}
			var cp: Variant=bytes_to_var(raw)
			if not cp is Dictionary or int(cp.audit.start_tick)!=int(entry.origin) or int(cp.audit.last_tick)!=int(entry.tick):
				return {}
		if origins!=expected_origins[index] or origins.size()>candidate.MAX_SEEK_PREFIX_ENTRIES or payload>candidate.MAX_SEEK_PREFIX_BYTES:
			return {}
		rows.append({"tick":target,"phase":phases[index],"order":order,"control_usec":times[0],"candidate_usec":times[1],"prefix_hits":candidate.seek_prefix_hits,"prefix_origins":origins,"prefix_payload_bytes":payload,"audit_start_tick":control.racecraft_audit.start_tick,"audit_sha256":PositionSegments047.digest(audit),"state_sha256":PositionSegments047.digest(state),"equal":true})
	for viewer in viewers:
		if var_to_bytes(viewer.export_data())!=reference or Codec.digest(viewer.checkpoints)!=original:
			return {}
	if Codec.digest(session.checkpoints)!=original or var_to_bytes(session.export_data())!=reference:
		return {}
	if not viewers[1].load_live_session(session) or viewers[1].seek_prefix_hits!=0 or not viewers[1]._seek_prefix_entries.is_empty():
		return {}
	return {"diagnostic_only":true,"audit_equality":true,"archive_equality":true,"normal_cache_equality":true,"source_reset":true,"rows":rows,"prefix_budget_bytes":viewers[1].MAX_SEEK_PREFIX_BYTES,"elapsed_usec":Time.get_ticks_usec()-started}
