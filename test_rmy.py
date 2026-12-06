import unittest
import tempfile
import time
import importlib.machinery
import importlib.util
import sys
import urllib.request
from pathlib import Path
from unittest import mock

RUNTIME_PATH = Path(__file__).with_name("rmy.pyw")
RUNTIME_LOADER = importlib.machinery.SourceFileLoader("rmy", str(RUNTIME_PATH))
RUNTIME_SPEC = importlib.util.spec_from_loader("rmy", RUNTIME_LOADER)
rmy = importlib.util.module_from_spec(RUNTIME_SPEC)
sys.modules["rmy"] = rmy
RUNTIME_LOADER.exec_module(rmy)
RmyError = rmy.RmyError
RmyInterpreter = rmy.RmyInterpreter
apply_rmy_icon = rmy.apply_rmy_icon
rmy_asset = rmy.rmy_asset


class RmyTests(unittest.TestCase):
    def test_create_element_page_and_options(self):
        interpreter = RmyInterpreter()
        with mock.patch.object(interpreter, "_create_page") as create:
            interpreter._instruction('Create-Element page 12 { -title="Ducks"; -size (400 300); }')
        self.assertIn("-id=12;", create.call_args.args[0])
        self.assertIn('-title="Ducks";', create.call_args.args[0])
        with mock.patch.object(interpreter, "_create_page") as create:
            interpreter._instruction("Create-Element page 13")
        self.assertIn("-id=13;", create.call_args.args[0])

    def test_named_sound_creation_and_play(self):
        interpreter = RmyInterpreter()
        sound = mock.Mock()
        with mock.patch.object(interpreter, "_load_sound", return_value=sound) as load:
            interpreter.run('{ quack=Create-Element sound "duck.wav"; sound.play(quack); }')
        self.assertEqual(load.call_args.args[0].name, "duck.wav")
        sound.play.assert_called_once_with()
        with self.assertRaisesRegex(RmyError, "unknown sound"):
            interpreter._instruction("sound.play(missing)")

    def test_image_import_and_element(self):
        interpreter = RmyInterpreter()
        with tempfile.TemporaryDirectory() as folder:
            interpreter.source_path = Path(folder) / "main.rmy"
            path = Path(folder) / "duck.png"
            rmy.Image.new("RGBA", (8, 6), "red").save(path)
            self.assertEqual(interpreter._expand_modules('%use ("duck.png")').strip(), "")
            state = {"drawings": [], "elements": []}
            with mock.patch.object(interpreter, "_window_by_id", return_value=(None, {}, state)), mock.patch.object(interpreter, "_refresh_windows"):
                interpreter._instruction('Create-Element image (10 20) "duck.png" 2')
            drawing = state["drawings"][0]
            self.assertEqual(drawing["image"].size, (8, 6))
            self.assertEqual(drawing["position"], "(10 20)")
            self.assertEqual(state["elements"][0]["kind"], "image")

    def test_overwrite_list_indexes(self):
        output, _ = self.execute('''
define public list ($a) [x:7,y:0,0:12];
$a[y]=math.add($a[y],1);
$a["x"]=42;
$a[0]=negative(3);
return join($a[y],",",$a[x],",",$a[0]);
''')
        self.assertEqual(output, ["1,42,-3"])

    def test_overwrite_local_list_index(self):
        output, _ = self.execute('''
define public list ($a) [y:0];
function move($position) { $position[y]=5; };
move($a);
return join("y=",$a[y]);
''')
        self.assertEqual(output, ["y=5"])

    def test_brace_guides_ignore_strings_comments_and_inline_opening(self):
        source = 'if ($a:3)\n{\n // }\n return "{";\n ~~ } ~~\n}\nif ($a:4) {\n}\n'
        pairs = rmy.RmyApp._brace_guide_pairs(source)
        self.assertEqual(len(pairs), 1)
        self.assertEqual(source[pairs[0][0]], "{")
        self.assertEqual(pairs[0][1], source.index('}\nif'))

    def execute(self, body):
        output = []
        code = RmyInterpreter(output.append).run(f"%code\n{body}\n%end")
        return output, code

    def test_variables_and_output(self):
        output, code = self.execute('define (^x^) { -val="duck"; } return "^x^";')
        self.assertEqual(output, ["duck"])
        self.assertEqual(code, 0)

    def test_rmy_icon_asset_and_window_application(self):
        self.assertTrue(rmy_asset("rmy-icon.png").is_file())
        window = mock.Mock()
        icon = object()
        with mock.patch("rmy.tk.PhotoImage", return_value=icon) as photo_image:
            apply_rmy_icon(window)
        photo_image.assert_called_once_with(master=window, file=str(rmy_asset("rmy-icon.png")))
        window.iconphoto.assert_called_once_with(True, icon)
        self.assertIs(window._rmy_icon, icon)

    def test_dotted_variable_names(self):
        output, _ = self.execute('''
define (^food.isfoodeaten^) {
 -val=$false;
}
^food.isfoodeaten^ = $true;
if (^food.isfoodeaten^ -eq $true) {
 return "eaten";
};
''')
        self.assertEqual(output, ["eaten"])

    def test_function_jump_and_bk(self):
        output, _ = self.execute('define [hello] { return "hi"; bk; } jump hello; return "done";')
        self.assertEqual(output, ["hi", "done"])

    def test_parameterized_function_three_declaration_forms(self):
        output, _ = self.execute('''
define first(!0,!1) {
 return "!0-!1";
 bk;
}
define function second(!0) {
 return "second=!0";
 bk;
}
function third(!0) {
 return "third=!0";
 bk;
}
jump first("duck","quack");
second("two");
jmp third("three");
''')
        self.assertEqual(output, ["duck-quack", "second=two", "third=three"])

    def test_variadic_join(self):
        interpreter = RmyInterpreter()
        interpreter.variables["duck"] = "quack"
        self.assertEqual(interpreter._value('join("a", "b", 3, $duck)'), "ab3quack")
        self.assertEqual(interpreter._value("join()"), "")

    def test_multiline_function(self):
        output, _ = self.execute('''
define [clicked] {
 return "first line";
 return "second line";
 bk;
}
jump clicked;
''')
        self.assertEqual(output, ["first line", "second line"])

    def test_function_can_jump_to_internal_label(self):
        output, _ = self.execute('''
define [clicked] {
 jump update;
 return "back";
 bk;
 update:
 ^message^ = "changed";
 bk;
}
define (^message^) { -val="old"; }
jump clicked;
return "^message^";
''')
        self.assertEqual(output, ["back", "changed"])

    def test_return_close_exits_cleanly(self):
        interpreter = RmyInterpreter()
        self.assertEqual(interpreter.run("%code\nreturn.close;\n%end"), 0)
        self.assertEqual(interpreter.windows, [])

    def test_return_exit_code_can_be_suppressed(self):
        interpreter = RmyInterpreter()
        self.assertEqual(interpreter.run("%code\nreturn.close 7 -DREC;\n%end"), 7)
        self.assertTrue(interpreter.suppress_exit_code)

    def test_exe_only_suppression(self):
        normal = RmyInterpreter()
        normal.run("%code\nreturn 0 -dECoEXE;\n%end")
        self.assertFalse(normal.suppress_exit_code)
        compiled = RmyInterpreter(compiled=True)
        compiled.run("%code\nreturn 0 -dECoEXE;\n%end")
        self.assertTrue(compiled.suppress_exit_code)

    def test_new_math_syntax_and_modulo(self):
        interpreter = RmyInterpreter()
        self.assertEqual(interpreter._value("math.add(6,2)"), 8)
        self.assertEqual(interpreter._value("7 % 3"), 1)
        self.assertEqual(interpreter._value("3 % 7"), 3)

    def test_typed_and_literal_variables(self):
        output, _ = self.execute('''
define int ($ducks) { -data=2; }
define string ($literal) { -data='$ducks'; }
return "$ducks.int";
return "$literal.string";
''')
        self.assertEqual(output, ["2", "$ducks"])

    def test_multifield_variable_reference(self):
        output, _ = self.execute('''
define string ($duck) {
 -quack="loud";
 -name="Daffy";
}
return "$duck[\"quack\"]";
return "$duck.mixed[string]";
''')
        self.assertEqual(output, ["loud", "loudDaffy"])

    def test_multifield_index_accepts_dash_bare_and_quoted_names(self):
        output, _ = self.execute('''
define public string ($pos) {
 -data="blank"
 -one="20"
 -two="40"
 -three="20"
 -four="40"
}
return join("The set is [",$pos[-one],", ",$pos[two],", ",$pos['three'],", ",$pos["four"],"]");
''')
        self.assertEqual(output, ["The set is [20, 40, 20, 40]"])

    def test_squit_pair_conversion(self):
        interpreter = RmyInterpreter()
        self.assertEqual(interpreter._pair("(3 7)", 10), (30, 70))

    def test_window_header_exit_flag(self):
        interpreter = RmyInterpreter()
        self.assertEqual(interpreter._window_block("-dc { -title 'x'; }", "window"), " -title 'x'; ")
        self.assertTrue(interpreter.suppress_exit_code)

    def test_explicit_path_module(self):
        with tempfile.TemporaryDirectory() as folder:
            module = Path(folder) / "duck.m"
            module.write_text('return "module loaded";', encoding="utf-8")
            source = f"%code\n%use ({module})\nreturn 0;\n%end"
            output = []
            RmyInterpreter(output.append).run(source)
            self.assertEqual(output, ["module loaded"])

    def test_key_repeat_global(self):
        interpreter = RmyInterpreter()
        event = type("KeyEvent", (), {"keysym": "a", "state": 0})()
        interpreter._keyboard_key(event)
        self.assertEqual(interpreter.variables["2"], "a:0")
        interpreter._keyboard_key(event)
        self.assertEqual(interpreter.variables["2"], "a:1")

    def test_battery_global_has_level_and_charging_fields(self):
        with mock.patch.object(RmyInterpreter, "_battery_status", return_value=(73, 1)):
            interpreter = RmyInterpreter()
            self.assertEqual(interpreter._value("$7"), 73)
            self.assertEqual(interpreter._value("$7[-val]"), 73)
            self.assertEqual(interpreter._value("$7[charging]"), 1)

    def test_battery_global_works_in_conditions(self):
        output = []
        with mock.patch.object(RmyInterpreter, "_battery_status", return_value=(95, 1)):
            RmyInterpreter(output.append).run('''%code
if ($7 -gt 90) { return "green"; };
%end''')
        self.assertEqual(output, ["green"])

    def test_env_std_selected_fields(self):
        output = []
        warnings = []
        source = '''#! init env.std | battery charging brightness
%code
return "$env.std[-batterylevel]";
return "$env.std[-charging]";
return "$env.std[-brightness]";
%end'''
        with mock.patch.object(RmyInterpreter, "_battery_status", return_value=(81, 1)), \
             mock.patch.object(RmyInterpreter, "_brightness_level", return_value=44):
            RmyInterpreter(output.append, warning=warnings.append).run(source)
        self.assertEqual(output, ["81", "1", "44"])
        self.assertEqual(warnings, [])

    def test_env_any_does_not_warn_until_sensitive_data_is_read(self):
        warnings = []
        source = "#! init env.std | any\n%code\nreturn 0;\n%end"
        with mock.patch.object(RmyInterpreter, "_battery_status", return_value=(50, 0)), \
             mock.patch.object(RmyInterpreter, "_wifi_status", return_value=("DuckNet", 1)), \
             mock.patch.object(RmyInterpreter, "_brightness_level", return_value=60), \
             mock.patch("rmy.platform.node", return_value="DuckPC"):
            RmyInterpreter(warning=warnings.append).run(source)
        self.assertEqual(warnings, [])

    def test_sensitive_env_warning_repeats_without_suppression(self):
        warnings = []
        source = '''#! init env.std | wifi_net computername
%code
return "$env.std[-wifinet]";
return "$env.std[-computername]";
%end'''
        with mock.patch.object(RmyInterpreter, "_wifi_status", return_value=("DuckNet", 1)), \
             mock.patch("rmy.platform.node", return_value="DuckPC"):
            RmyInterpreter(output=lambda _value: None, warning=warnings.append).run(source)
        self.assertEqual(warnings, [
            "Warning: This file may be harmful to your computer",
            "Warning: This file may be harmful to your computer",
        ])

    def test_suppress_warning_reduces_sensitive_warning_to_once(self):
        warnings = []
        source = '''#! init env.std | wifi_net computername --suppress_warning
%code
return "$env.std[-wifinet]";
return "$env.std[-computername]";
%end'''
        with mock.patch.object(RmyInterpreter, "_wifi_status", return_value=("DuckNet", 1)), \
             mock.patch("rmy.platform.node", return_value="DuckPC"):
            RmyInterpreter(output=lambda _value: None, warning=warnings.append).run(source)
        self.assertEqual(warnings, ["Warning: This file may be harmful to your computer"])

    def test_google_slides_output_tag(self):
        interpreter = RmyInterpreter()
        interpreter.run('''%code
define string ($word) { -data="ducks"; }
<gs=Rmy.Lk>:
output join("I love ",$word);
<gs=Rmy.Count>:
output math.add(2,3);
%end''')
        self.assertEqual(interpreter.gs_outputs, {"Rmy.Lk": "I love ducks", "Rmy.Count": 5})

    def test_google_slides_output_requires_tag(self):
        with self.assertRaisesRegex(RmyError, "active <gs=name>"):
            RmyInterpreter().run("%code\noutput 'no tag';\n%end")

    def test_get_time_returns_current_64_bit_unix_seconds(self):
        before = int(time.time())
        output, code = self.execute("return get-time;")
        value = int(output[0])
        after = int(time.time())
        self.assertEqual(code, 0)
        self.assertIsInstance(value, int)
        self.assertGreaterEqual(value, before)
        self.assertLessEqual(value, after)
        self.assertGreaterEqual(value, -(2**63))
        self.assertLessEqual(value, 2**63 - 1)

    def test_bin_type_and_setbin(self):
        output, _ = self.execute('''
define public bin 6 ($ducks) { -val=000000; }
setbin $ducks 3 1;
return $ducks;
''')
        self.assertEqual(output, ["001000"])

    def test_run_executes_command_stored_in_variable(self):
        output, _ = self.execute('''
define public string ($command) { -data='return "dynamic"'; }
run $command;
''')
        self.assertEqual(output, ["dynamic"])

    def test_contains_symbolic_conditions_and_not(self):
        interpreter = RmyInterpreter()
        interpreter.variables["quack"] = "DUMMY"
        self.assertTrue(interpreter._condition('$quack -contains "DUM"'))
        self.assertTrue(interpreter._condition('$quack#"DUM"'))
        self.assertTrue(interpreter._condition('$quack##"YMD"'))
        self.assertTrue(interpreter._condition('$quack%"ZMY"'))
        self.assertTrue(interpreter._condition('!($quack:"duck")'))
        self.assertTrue(interpreter._condition('12|3'))
        self.assertTrue(interpreter._condition('$quack:"DUMMY"&$quack#"D"'))

    def test_grouped_not_with_compact_and_chain(self):
        interpreter = RmyInterpreter()
        interpreter.variables["4"] = 280
        interpreter.variables["5"] = 310
        self.assertFalse(interpreter._condition("!($4 -gt 270&$4 -lt 320&$5 -gt 300&$5 -lt 320)"))
        interpreter.variables["5"] = 400
        self.assertTrue(interpreter._condition("!($4 -gt 270&$4 -lt 320&$5 -gt 300&$5 -lt 320)"))
        self.assertTrue(interpreter._condition("!($4 -gt 270&$4 -lt 320&$5 -gt 320&$5 -lt 320)"))

    def test_symbolic_order_comparison_aliases(self):
        interpreter = RmyInterpreter()
        interpreter.variables["value"] = 5
        self.assertTrue(interpreter._condition("$value>4"))
        self.assertTrue(interpreter._condition("$value<6"))
        self.assertTrue(interpreter._condition("$value>=5"))
        self.assertTrue(interpreter._condition("$value=>5"))
        self.assertTrue(interpreter._condition("$value<=5"))
        self.assertTrue(interpreter._condition("$value=<5"))
        self.assertTrue(interpreter._condition("$value>4&$value=<5"))

    def test_named_function_parameters_are_local_and_angle_brackets_read_global(self):
        output, _ = self.execute('''
$0 = 9;
function quack($0) {
 if ($0:1) { return join("local=",$0,",global=",<$0>); };
};
quack(1);
''')
        self.assertEqual(output, ["local=1,global=9"])

    def test_compact_declarations_lists_and_other_fallback(self):
        output, _ = self.execute(r'''
define public int ($duck) 5;
define public list ($quack) \string([0:"quack",1:"thing",quack:"Quack!",&other:"others"]);
return join($duck,":",$quack[0],":",$quack[1],":",$quack[quack],":",$quack[missing]);
''')
        self.assertEqual(output, ["5:quack:thing:Quack!:others"])

    def test_try_except_yes_finally_and_output_text(self):
        output, code = self.execute(r'''
define public list ($ducks) \string([0:"quack",&other:"others"]);
try { $ducks[quacking]; };
except "&other.type" { output.text([FFFF00,0000,"W:"],[default,0000," missing index"]); };
yes { return "not reached"; };
finally { return 0; };
''')
        self.assertEqual(output, ["W: missing index"])
        self.assertEqual(code, 0)

    def test_try_yes_runs_when_no_exception(self):
        output, _ = self.execute(r'''
define public list ($ducks) \string([0:"quack",&other:"others"]);
try { $ducks[0]; };
except "&other.type" { return "bad"; };
yes { return "yes"; };
finally { };
''')
        self.assertEqual(output, ["yes"])

    def test_output_text_style_bits_are_strikethrough_underline_bold_italic(self):
        rich = []
        interpreter = RmyInterpreter(output=lambda _value: None, rich_output=rich.append)
        interpreter.run('%code\noutput.text([FF0000,1000,"S"],[00FF00,0100,"U"],[000000,0010,"B"],[default,0001,"I"]);\n%end')
        self.assertEqual(rich, [[
            ("FF0000", "1000", "S"), ("00FF00", "0100", "U"),
            ("000000", "0010", "B"), ("default", "0001", "I"),
        ]])

    def test_double_slash_comment_ends_at_newline(self):
        output, _ = self.execute('return "before"; // return "hidden";\nreturn "after";')
        self.assertEqual(output, ["before", "after"])

    def test_else_elseif_and_conditional_variable_data(self):
        output, _ = self.execute('''
define public int ($case) { -data=2; }
define public string ($ducks) {
 -data="nothing"@($case:0)
 -data="$case"@(!$case:0)
}
if ($case:0) { return "zero"; } elseif ($case:2) { return $ducks; } else { return "other"; };
''')
        self.assertEqual(output, ["2"])

    def test_question_colon_conditional_blocks(self):
        output, _ = self.execute('''
define public int ($ducks) 3;
($ducks:3) ? {
 return "true";
}; : {
 return "false";
};
($ducks:4) ? { return "wrong"; }; : { return "also false"; };
''')
        self.assertEqual(output, ["true", "also false"])

    def test_question_conditional_may_omit_false_block(self):
        output, _ = self.execute('''
define public int ($ducks) 2;
($ducks:3) ? { return "hidden"; };
return "continued";
''')
        self.assertEqual(output, ["continued"])

    def test_force_async_wait_can_resume_during_blocking_wait(self):
        output, _ = self.execute('''
define public int ($done) { -data=0; }
wait -w 0.01 -f { $done=1; };
wait -all 40;
return join("",$done);
''')
        self.assertEqual(output, ["1"])

    def test_get_setting_time_format(self):
        output, _ = self.execute('return join("",Get-Setting("Time format"));')
        self.assertEqual(output, ["24"])

    def test_change_setting_time_format(self):
        interpreter = RmyInterpreter()
        interpreter._instruction("Change-Setting (Time format) (12)")
        self.assertEqual(interpreter._get_setting("Time format"), 12)

    def test_start_server_uses_requested_address(self):
        interpreter = RmyInterpreter()
        interpreter._start_server("127.0.0.1:0")
        try:
            port = interpreter._servers[0].server_address[1]
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2) as response:
                self.assertEqual(response.read(), b"Rmy server is running")
        finally:
            interpreter._close_windows()

    def test_create_and_read_server_variable_commands(self):
        output = []
        interpreter = RmyInterpreter(output.append)
        interpreter.variables["server"] = "127.0.0.1:0"
        interpreter.variable_fields["server"] = {"data": "127.0.0.1:0"}
        interpreter._instruction("Create-Server ($server)")
        try:
            self.assertRegex(interpreter.variables["server"], r"^http://127\.0\.0\.1:\d+/$")
            interpreter._instruction("Read-Server ($server)")
            self.assertEqual(output, ["Rmy server is running"])
            self.assertEqual(interpreter.variable_fields["server"]["data"], "Rmy server is running")
        finally:
            interpreter._close_windows()

    def test_label_jump_and_bk(self):
        output, _ = self.execute('jump part; return "back"; return 0;\n:part:\nreturn "there"; bk;')
        self.assertEqual(output, ["there", "back"])

    def test_if_and_while(self):
        output, _ = self.execute(
            'define (^x^) { -val=0; } while (^x^ -lt 2) { return "^x^"; ^x^ = 2; }; '
            'if (^x^ -eq 2) { return "yes"; };'
        )
        self.assertEqual(output, ["0", "yes"])

    def test_if_brace_may_start_on_the_next_line(self):
        output, _ = self.execute('''
define public int ($ducks) 3;
if ($ducks:3)
{
 return "yes";
};
''')
        self.assertEqual(output, ["yes"])

    def test_outer_brace_program_wrapper(self):
        output = []
        code = RmyInterpreter(output.append).run('''
{
 define public int ($ducks) 3;
 if ($ducks:3)
 {
  return "wrapped";
 };
}
''')
        self.assertEqual(output, ["wrapped"])
        self.assertEqual(code, 0)

    def test_outer_brace_wrapper_rejects_trailing_code(self):
        with self.assertRaisesRegex(RmyError, "Nothing may follow"):
            RmyInterpreter().run('{ return "inside"; } return "outside";')

    def test_wrapper_required(self):
        with self.assertRaises(RmyError):
            RmyInterpreter().run('return "no wrapper";')

    def test_closed_inline_and_multiline_comments(self):
        output, _ = self.execute('''
return "before"; ~~ ignored return "wrong"; ~~
~~ ignored across
several lines ~~
return "after";
''')
        self.assertEqual(output, ["before", "after"])

    def test_comment_markers_inside_text(self):
        output, _ = self.execute('return "~~duck~~";')
        self.assertEqual(output, ["~~duck~~"])

    def test_unclosed_comment_is_an_error(self):
        with self.assertRaisesRegex(RmyError, "was not closed"):
            self.execute('return "before"; ~~ no ending')

    def test_math_operations(self):
        output, _ = self.execute(
            'define (^x^) { -val=math.add 2 3; } '
            '^x^ = math.multiply ^x^ 4; return "^x^"; '
            'return "root=math.sqrt 81";'
        )
        self.assertEqual(output[0], "20")

    def test_all_math_values(self):
        interpreter = RmyInterpreter()
        self.assertEqual(interpreter._value("math.add 7 5"), 12)
        self.assertEqual(interpreter._value("math.sub 7 5"), 2)
        self.assertEqual(interpreter._value("math.multiply 7 5"), 35)
        self.assertEqual(interpreter._value("math.div 7 2"), 3.5)
        self.assertEqual(interpreter._value("math.POW 2 8"), 256)
        self.assertEqual(interpreter._value("math.sqrt 81"), 9)
        self.assertEqual(interpreter._value("math.abs(negative(7))"), 7)
        self.assertEqual(interpreter._value("positive(negative(0.5))"), 0.5)

    def test_negative_and_positive_number_wrappers(self):
        output, _ = self.execute('''
define public int ($whole) negative(3);
define public float ($fraction) negative(0.5);
return join($whole,",",$fraction,",",math.abs($whole),",",positive($whole));
''')
        self.assertEqual(output, ["-3,-0.5,3,3"])

    def test_signed_number_wrappers_reject_text(self):
        with self.assertRaisesRegex(RmyError, "negative only accepts a number"):
            self.execute('return negative("duck");')

    def test_keyboard_aliases(self):
        interpreter = RmyInterpreter()
        interpreter.variables["0"] = "space"
        for alias in interpreter.KEY_ALIASES:
            self.assertEqual(interpreter._value(alias), "space")
            self.assertEqual(interpreter._value(f'"key={alias}"'), "key=space")

    def test_keyboard_alias_in_condition(self):
        interpreter = RmyInterpreter()
        interpreter.variables["0"] = "Return"
        self.assertTrue(interpreter._condition('$0 -eq "Return"'))
        self.assertTrue(interpreter._condition('^^key^.key^ -eq "Return"'))

    def test_key_event_updates_value_then_runs_action(self):
        interpreter = RmyInterpreter()
        observed = []
        interpreter._run_action = lambda action: observed.append((action, interpreter.variables["0"]))
        event = type("KeyEvent", (), {"keysym": "Left"})()
        interpreter._keyboard_key(event, "[movePlayer]")
        self.assertEqual(observed, [("[movePlayer]", "Left")])

    def test_mouse_globals_track_click_and_position(self):
        interpreter = RmyInterpreter()
        event = type("MouseEvent", (), {"x": 24, "y": 36})()
        state = {"scale": 1, "draggable": False, "hover": None}
        interpreter._mouse_button(event, None, state, True)
        self.assertEqual((interpreter.variables["3"], interpreter.variables["4"], interpreter.variables["5"]), (1, 24, 36))
        interpreter._mouse_button(event, None, state, False)
        self.assertEqual(interpreter.variables["3"], 0)

    def test_right_mouse_global_tracks_click_and_position(self):
        interpreter = RmyInterpreter()
        event = type("MouseEvent", (), {"x": 48, "y": 72})()
        state = {"scale": 1, "hover": None}
        interpreter._mouse_right_button(event, state, True)
        self.assertEqual((interpreter.variables["6"], interpreter.variables["4"], interpreter.variables["5"]), (1, 48, 72))
        interpreter._mouse_right_button(event, state, False)
        self.assertEqual(interpreter.variables["6"], 0)

    def test_mouse_globals_use_squit_coordinates(self):
        interpreter = RmyInterpreter()
        event = type("MouseEvent", (), {"x": 25, "y": 40})()
        state = {"scale": 10, "hover": None}
        interpreter._mouse_location(event, [], state)
        self.assertEqual((interpreter.variables["4"], interpreter.variables["5"]), (2.5, 4))

    def test_public_and_private_variable_rules(self):
        output, _ = self.execute('''
define private int ($secret) { -data=7; }
define public int ($calculated) { -data=0; }
define public int ($copy) { -data=0; }
define public string ($joined) { -data=""; }
$calculated = math.add($secret,2);
$copy = $secret;
$joined = join($secret," ducks");
return "$calculated,$copy,$joined";
return math.add($secret,300);
''')
        self.assertEqual(output, ["2,7,7 ducks", "307"])

    def test_short_visibility_declaration_defaults_to_zero(self):
        interpreter = RmyInterpreter()
        interpreter.run("%code\ndefine public int ($main).\n%end")
        self.assertEqual(interpreter.variables["main"], 0)
        self.assertEqual(interpreter.variable_visibility["main"], "public")

    def test_nullable_typed_variable_accepts_null(self):
        interpreter = RmyInterpreter()
        interpreter.run('''%code
define public float ($ducks)? {
 -val=null;
}
%end''')
        self.assertIsNone(interpreter.variables["ducks"])
        self.assertTrue(interpreter.variable_nullable["ducks"])

    def test_non_nullable_declaration_rejects_null(self):
        with self.assertRaisesRegex(RmyError, r"^NullError: A variable cannot have a null value$"):
            self.execute("define public float ($ducks) { -val=null; }")

    def test_nullable_assignment_accepts_null(self):
        interpreter = RmyInterpreter()
        interpreter.run("%code\ndefine public int ($score)? { -data=7; }\n$score = null;\n%end")
        self.assertIsNone(interpreter.variables["score"])

    def test_non_nullable_assignment_rejects_null(self):
        with self.assertRaisesRegex(RmyError, r"^NullError: A variable cannot have a null value$"):
            self.execute("define public int ($score) { -data=7; } $score = null;")

    def test_update_block_is_removed_and_saved(self):
        interpreter = RmyInterpreter()
        body = interpreter._extract_definitions('define public int ($ticks) { -data=0; } UPDATE { $ticks = math.add($ticks,1); };')
        remaining = interpreter._extract_updates(body)
        self.assertNotIn("UPDATE", remaining.upper())
        self.assertEqual(len(interpreter.update_blocks), 1)
        interpreter._execute(*interpreter.update_blocks[0])
        self.assertEqual(interpreter.variables["ticks"], 1)

    def test_update_block_runs_after_window_draw(self):
        interpreter = RmyInterpreter()
        body = interpreter._extract_definitions('define public int ($ticks) { -data=0; } UPDATE { $ticks = math.add($ticks,1); };')
        interpreter._extract_updates(body)
        events = []

        class FakeWindow:
            def winfo_exists(self):
                return True

            def title(self, _value):
                pass

        interpreter._draw_scene = lambda _canvas, _state: events.append(("draw", interpreter.variables["ticks"]))
        interpreter.windows = [(FakeWindow(), {}, {"canvas": object(), "overlay": False})]
        interpreter._refresh_windows()
        events.append(("after", interpreter.variables["ticks"]))
        self.assertEqual(events, [("draw", 0), ("after", 1)])

    def test_window_and_overlay_destroy_use_the_same_ids(self):
        interpreter = RmyInterpreter()
        destroyed = []
        interpreter._destroy_window = destroyed.append
        interpreter._instruction("window.destroy(7)")
        interpreter._instruction("overlay.destroy(duck)")
        self.assertEqual(destroyed, ["7", "duck"])

    def test_self_destroy_forms_stop_rmy(self):
        for command in ("self.destroy()", "process.destroy(self)", "process.destroy(rmy)"):
            interpreter = RmyInterpreter()
            interpreter._close_windows = mock.Mock()
            interpreter._instruction(command)
            self.assertEqual(interpreter.exit_code, 0)
            interpreter._close_windows.assert_called_once()

    def test_process_create_and_destroy_tracks_owned_process(self):
        interpreter = RmyInterpreter()
        process = mock.Mock()
        process.poll.return_value = None
        with mock.patch("rmy.subprocess.Popen", return_value=process) as popen:
            interpreter._instruction("process.create(<notepad.exe>,<editor>)")
        popen.assert_called_once_with(["notepad.exe"])
        interpreter._instruction("process.destroy(<notepad.exe>,<editor>)")
        process.terminate.assert_called_once()
        self.assertNotIn("editor", interpreter.processes)

    def test_render_registers_live_display_capture(self):
        interpreter = RmyInterpreter()
        state = {"id": "9", "drawings": []}
        interpreter.windows = [(object(), {}, state)]
        interpreter._instruction(
            "render(display.capture (0 0) (10 0) (10 10) (0 10) 1, "
            "(0 0) (20 0) (20 20) (0 20) 9)"
        )
        self.assertEqual(state["drawings"][0]["kind"], "capture")
        self.assertEqual(state["drawings"][0]["display_id"], "1")

    def test_capture_image_belongs_to_destination_canvas(self):
        interpreter = RmyInterpreter()
        canvas = mock.Mock()
        state = {"images": []}
        photo = object()
        with mock.patch("rmy.ImageTk.PhotoImage", return_value=photo) as photo_image:
            interpreter._canvas_image(canvas, state, object(), 4, 5)
        photo_image.assert_called_once_with(mock.ANY, master=canvas)
        canvas.create_image.assert_called_once_with(4, 5, image=photo, anchor="nw", tags=("rmy-drawing",))
        self.assertEqual(state["images"], [photo])

    def test_modify_element_adds_click_action_to_shape(self):
        interpreter = RmyInterpreter()
        drawing = {"kind": "shape", "fill": "FFFFFF", "click": "none"}
        element = {"local_id": 0, "kind": "shape", "payload": drawing, "active": True}
        state = {"id": "2", "elements": [element]}
        interpreter.windows = [(object(), {}, state)]
        interpreter._refresh_windows = mock.Mock()

        interpreter._instruction('Modify-Element 0:2 "000000%60" shapeClicked()')

        self.assertEqual(drawing["click"], "shapeClicked()")
        self.assertEqual(drawing["fill"], "000000%60")
        interpreter._refresh_windows.assert_called_once()

    def test_create_shape_accepts_space_separated_window_id(self):
        interpreter = RmyInterpreter()
        state = {"id": "2", "drawings": [], "elements": []}
        interpreter.windows = [(object(), {}, state)]
        interpreter._refresh_windows = mock.Mock()

        interpreter._instruction("Create-Element Shape (0 0) (10 0) (10 10) (0 10) 2")

        self.assertEqual(len(state["drawings"]), 1)
        self.assertEqual(state["drawings"][0]["points"], "(0 0) (10 0) (10 10) (0 10)")

    def test_simplified_text_shape_and_box_element_syntax(self):
        interpreter = RmyInterpreter()
        state = {"id": "2", "drawings": [], "elements": []}
        interpreter.windows = [(object(), {}, state)]
        interpreter._refresh_windows = mock.Mock()

        interpreter._instruction('Create-Element text "000000" (0 0) "Ducks" 2 -click ducks()')
        interpreter._instruction('Create-Element Shape (0 0) (10 0) (10 10) (0 10) 2 -fill "00FF00" -click ducks()')
        interpreter._instruction('Create-Element Box (20 20) (30 40) 2 -fill "FF0000"')

        self.assertEqual(state["drawings"][0]["text"], '"Ducks"')
        self.assertEqual(state["drawings"][0]["click"], "ducks()")
        self.assertEqual(state["drawings"][1]["fill"], '"00FF00"')
        self.assertEqual(state["drawings"][1]["click"], "ducks()")
        self.assertEqual(state["drawings"][2]["points"], "(20 20) (30 20) (30 40) (20 40)")

    def test_relative_any_and_absolute_element_references(self):
        interpreter = RmyInterpreter()
        canvas = object()
        elements = [
            {"local_id": 0, "absolute_id": 75, "kind": "shape", "payload": {}, "active": True},
            {"local_id": 1, "absolute_id": 76, "kind": "text", "payload": {}, "active": True},
        ]
        state = {"id": "2", "elements": elements, "canvas": canvas}
        interpreter.windows = [(object(), {}, state)]
        interpreter._draw_scene = mock.Mock()

        interpreter._instruction("Disable-Element abs|76")
        self.assertTrue(elements[0]["active"])
        self.assertFalse(elements[1]["active"])
        interpreter._instruction("Disable-Element rel|any:2")
        self.assertFalse(elements[0]["active"])
        self.assertFalse(elements[1]["active"])

    def test_page_jump_supports_numbers_directions_and_this_math(self):
        interpreter = RmyInterpreter()
        pages = []
        for number in range(1, 5):
            window = mock.Mock()
            pages.append({"page_number": number, "window": window})
        interpreter.pages = pages
        interpreter.current_page = 1

        interpreter._instruction("page.jump(next)")
        self.assertEqual(interpreter.current_page, 2)
        interpreter._instruction("page.jump(@{math.add(this,2)})")
        self.assertEqual(interpreter.current_page, 4)
        interpreter._instruction("page.jump(prev)")
        self.assertEqual(interpreter.current_page, 3)
        interpreter._instruction("page.jump(this)")
        self.assertEqual(interpreter.current_page, 3)

    def test_modern_element_click_calls_parenthesized_function(self):
        interpreter = RmyInterpreter()
        drawing = {"kind": "shape", "fill": "000000", "click": "ducks()"}
        element = {"local_id": 1, "kind": "shape", "payload": drawing, "active": True}
        state = {"id": "2", "elements": [{"kind": "window", "payload": {}}, element], "canvas": object()}
        interpreter.windows = [(object(), {}, state)]
        interpreter._refresh_windows = mock.Mock()
        interpreter._draw_scene = mock.Mock()
        interpreter._extract_definitions("function ducks() { Disable-Element 1:2 };")

        interpreter._run_action("ducks()")

        self.assertFalse(element["active"])


if __name__ == "__main__":
    unittest.main()
