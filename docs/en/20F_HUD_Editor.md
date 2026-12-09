# 20F — HUD Editor (HUD-08)

<<<<<<< HEAD
[Русский](../ru/20F_HUD_Editor.md) · English
=======
[Русский](../ru/20F_HUD_Editor.md) · [English](../en/20F_HUD_Editor.md)
>>>>>>> 3474f91986a4a21faef329e494d88df2648f21f7

> YORIK-A · Rev. 1.0 · Visual customization of the project's Web HUD. Functional minimum based on 20.A and existing requirements.

![HUD Editor](../assets/20F_HUD_assets/20F_01_HUD_Editor.svg)

## 20F.1. Purpose and structure

React/TypeScript, HTML/CSS/SVG, Interact.js for drag/resize. The editor uses the same components as the operational HUD, with a separate editing mode. No custom graphics engine, simulation environment, general-purpose website builder or native app. First implement a working JSON layout, then drag/resize, properties and bindings, then profile management. Tablet and desktop editing; a mouse is preferable for complex layouts where possible.

| Element | Function / change |
|---|---|
| Profile selector | Factory/default, operator/custom, copy/new; select layout for screen/viewport |
| Screen selector | Select page/operating mode to edit |
| Canvas | Preview widget placement, transparency and overlays on video/static background |
| Widget selection | Selection outline and handles, drag and resize, snap/grid if required |
| Add widget | Select from Widget Library |
| Duplicate / Remove | Copy an instance or remove an eligible element; mandatory functions cannot be removed |
| Property panel | X/Y, width/height, layer/z-order, icon, text, units, font, color, background, border, opacity, visibility, state styling, supported interaction |
| Data binding | Select permitted Data ID from SDH registry; validate type/units and data validity |
| Action binding | Select registered SCH action, typed parameters and permitted gestures; no arbitrary JS/API/hardware command |
| Preview | Visual preview only; no motion/camera/light commands executed |
| Save / Apply | Validate profile, save JSON on Pi 5 and explicitly apply |
| Cancel | Discard draft and restore active profile |
| Reset layout | Restore supplied layout with confirmation |
| Import / Export | Transfer JSON with schema version, validation and compatibility; do not run embedded scripts |

Widget Library: Indicator, Numeric Value, Gauge, Button, Slider, MotionSlider, PTZJoystick, VideoSurface, Crosshair, Graph, StatusTray, Popup/NavigationDrawer and specialized components as needed. Reuse visual diagnostics instruments; change purpose only within bindings supported by the widget type. No visual programming of motion algorithms. Implementing a new widget type remains a source-code task.

## 20F.2. Customization boundaries

A profile includes schema version, identifier, viewport/orientation, screen IDs, widget IDs/type, geometry/layer, style and registered bindings. Arbitrary coordinates and dimensions within the container, permitted overlays and touch areas. Separate profiles for different aspect ratios if required; verify minimum motion control sizes and access to critical buttons. Keep the Status Tray compact, operational layout Video First; Photo Viewer retains only the photo and ×, HUD-00 does not become a control screen. The editor does not change runtime control authority or safety. Mandatory STOP of an active program, connection-loss/critical-restriction indication and return to operating screen cannot be removed, hidden or reassigned through arbitrary JSON. Protection belongs to SCH/SSM/executors, not the editor. Do not add independent lateral control with conventional wheels: Slide appears only when the applied profile permits it.

Edit Mode opens after confirmed stop/pause and requires appropriate permissions. Block all real actions of edited elements; commands are not cached or sent after closing. Save validated JSON with expected revision; an invalid/incompatible profile is not activated. Retain working and supplied fallback profiles. If loading fails, restore a valid profile with explicit notification; do not continue movement. Closing the editor/returning to Main HUD does not automatically resume a program.

## 20F.3. Practical implementation

<<<<<<< HEAD
Use the common configuration in 19.K, not a new database. Verify touch/pointer handling, drag/resize cancellation, scaling, absence of unintended commands, saving/transferring profiles, invalid bindings and mandatory elements, operation across resolution changes, permissions and reconnect. Exact JSON schemas, Data/Command ID naming, library versions, layout bounds and editor constraints are defined when implementing actual components. The graphical mockup illustrates layout principles rather than the final design. Related: [20](20_Operator_HUD.md), [20B](20B_System_Status.md), [20E](20E_Settings.md), 19.F/G/K.
=======
Use the common configuration in 19.K, not a new database. Verify touch/pointer handling, drag/resize cancellation, scaling, absence of unintended commands, saving/transferring profiles, invalid bindings and mandatory elements, operation across resolution changes, permissions and reconnect. Exact JSON schemas, Data/Command ID naming, library versions, layout bounds and editor constraints are defined when implementing actual components. The graphical mockup illustrates layout principles rather than the final design. Related: [20](../ru/20_Operator_HUD.md), [20B](../ru/20B_System_Status.md), [20E](20E_Settings.md), 19.F/G/K.
>>>>>>> 3474f91986a4a21faef329e494d88df2648f21f7
