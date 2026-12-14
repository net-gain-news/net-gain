<?php
/**
 * When a show's market snapshot is taken: the per-show time and time zone the pipeline reads the index sheet at, each
 * weekday. Markets trade almost around the clock, so this is a moment the show chooses, not a market close.
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class Net_Gain_Index_Schedule {

	const DEFAULT_TIME = '16:10';
	const DEFAULT_ZONE = 'America/New_York';

	/** Short names people use for these zones all year; any other zone uses its own current abbreviation. */
	const ZONE_LABELS = array(
		'America/New_York'    => 'ET',
		'America/Toronto'     => 'ET',
		'America/Chicago'     => 'CT',
		'America/Denver'      => 'MT',
		'America/Los_Angeles' => 'PT',
		'America/Vancouver'   => 'PT',
	);

	/** Meta/form sanitizer: a 24-hour "HH:MM", else the default. */
	public static function sanitize_time( $raw ) {
		$raw = is_string( $raw ) ? trim( $raw ) : '';
		return preg_match( '/^([01]\d|2[0-3]):[0-5]\d$/', $raw ) ? $raw : self::DEFAULT_TIME;
	}

	/** Meta/form sanitizer: a named zone, else the default. */
	public static function sanitize_zone( $raw ) {
		$zone = Net_Gain_Timezones::sanitize( $raw );
		return '' !== $zone ? $zone : self::DEFAULT_ZONE;
	}

	public static function time( $show_id ) {
		return self::sanitize_time( get_post_meta( $show_id, 'ng_index_snapshot_time', true ) );
	}

	public static function zone( $show_id ) {
		return self::sanitize_zone( get_post_meta( $show_id, 'ng_index_snapshot_timezone', true ) );
	}

	/** Today's date in the show's snapshot zone, which is the day a snapshot belongs to. */
	public static function today( $show_id ) {
		return wp_date( 'Y-m-d', null, new DateTimeZone( self::zone( $show_id ) ) );
	}

	/** "4p ET", "4:10p ET": how the time is said on the site and in scripts. */
	public static function label( $show_id ) {
		$zone             = self::zone( $show_id );
		list( $hour, $min ) = array_map( 'intval', explode( ':', self::time( $show_id ) ) );
		$clock            = (string) ( $hour % 12 ? $hour % 12 : 12 );
		if ( $min ) {
			$clock .= ':' . sprintf( '%02d', $min );
		}
		$name = self::ZONE_LABELS[ $zone ] ?? ( new DateTime( 'now', new DateTimeZone( $zone ) ) )->format( 'T' );
		return $clock . ( $hour < 12 ? 'a ' : 'p ' ) . $name;
	}
}
