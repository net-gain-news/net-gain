<?php
/**
 * Checks for Net_Gain_Step_Status::script_phase - what lets the host reach the review screen.
 *
 *     php net-gain-studio/tests/script-phase-test.php      (prints PASS/FAIL lines, ends with ALL PASSED)
 */

define( 'ABSPATH', '/x/' );
class WP_Error { public function __construct( $code = '', $message = '', $data = '' ) {} }
require __DIR__ . '/../includes/helpers/class-step-status.php';

$fail = 0;
function check( $name, $cond ) { global $fail; echo ( $cond ? 'PASS ' : 'FAIL ' ) . $name . "\n"; if ( ! $cond ) { $fail++; } }

$S     = 'Net_Gain_Step_Status';
$with  = function ( $status ) { return array( 'script_generated' => array( 'status' => $status, 'at' => null, 'note' => '' ) ); };

check( 'a finished script is ready', 'ready' === $S::script_phase( $with( 'done' ) ) );
check( 'a suspiciously short script is still shown to the host', 'ready' === $S::script_phase( $with( 'degraded' ) ) );
check( 'a script being written is not ready', 'writing' === $S::script_phase( $with( 'in_progress' ) ) );
check( 'a failed script is not ready', 'failed' === $S::script_phase( $with( 'failed' ) ) );
check( 'a script not yet started is not ready', 'waiting' === $S::script_phase( $with( 'pending' ) ) );
check( 'a queued script is treated as not started', 'waiting' === $S::script_phase( $with( 'queued' ) ) );
check( 'a brand-new episode is waiting', 'waiting' === $S::script_phase( $S::default_status() ) );
check( 'missing or malformed status is waiting, never ready', 'waiting' === $S::script_phase( array() ) && 'waiting' === $S::script_phase( '' ) && 'waiting' === $S::script_phase( null ) );
check( 'a reviewed step alone does not make it ready', 'waiting' === $S::script_phase( array( 'script_reviewed' => array( 'status' => 'done' ) ) ) );

// --- slow scripts -------------------------------------------------------------------------------------
$at    = function ( $status, $when ) { return array( 'script_generated' => array( 'status' => $status, 'at' => $when, 'note' => '' ) ); };
check( 'a script started 5 minutes ago is not slow', ! $S::script_is_slow( $at( 'in_progress', '2026-12-01 16:12:00' ), '2026-12-01 16:17:00' ) );
check( 'one started 14 minutes ago is not slow', ! $S::script_is_slow( $at( 'in_progress', '2026-12-01 16:12:00' ), '2026-12-01 16:26:00' ) );
check( 'one started 15 minutes ago is slow', $S::script_is_slow( $at( 'in_progress', '2026-12-01 16:12:00' ), '2026-12-01 16:27:00' ) );
check( 'one started an hour ago is slow', $S::script_is_slow( $at( 'in_progress', '2026-12-01 15:12:00' ), '2026-12-01 16:27:00' ) );
check( 'a finished script is never slow, however old', ! $S::script_is_slow( $at( 'done', '2026-11-01 16:12:00' ), '2026-12-01 16:27:00' ) );
check( 'a failed or unstarted script is not "slow"', ! $S::script_is_slow( $at( 'failed', '2026-12-01 15:12:00' ), '2026-12-01 16:27:00' ) && ! $S::script_is_slow( $at( 'pending', null ), '2026-12-01 16:27:00' ) );
check( 'no start time recorded is not slow', ! $S::script_is_slow( $at( 'in_progress', null ), '2026-12-01 16:27:00' ) && ! $S::script_is_slow( $at( 'in_progress', '' ), '2026-12-01 16:27:00' ) );
check( 'garbage times are not slow', ! $S::script_is_slow( $at( 'in_progress', 'soon' ), '2026-12-01 16:27:00' ) && ! $S::script_is_slow( $at( 'in_progress', '2026-12-01 16:12:00' ), 'later' ) );

echo $fail ? "FAILED: $fail\n" : "ALL PASSED\n";
exit( $fail ? 1 : 0 );
