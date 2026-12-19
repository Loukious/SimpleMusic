package com.maxrave.domain.notification

import kotlinx.coroutines.flow.StateFlow

/**
 * Desktop-only gateway for native operating-system notifications.
 *
 * Implementations own their native threading, permission lifecycle, and notification handles.
 * Callers only submit logical notification IDs, so no Nucleus or platform type leaks into the UI
 * or media layers.
 */
interface DesktopNotificationManager {
    val permissionState: StateFlow<DesktopNotificationPermissionState>

    /** Starts platform initialization and reads notification authorization. */
    fun initialize()

    /** Re-reads macOS authorization after the app regains focus from System Settings. */
    fun refreshPermission()

    /**
     * Posts or replaces a notification under [id]. This method never blocks its caller.
     */
    fun post(
        id: String,
        title: String,
        message: String,
    )

    /** Dismisses a delivered or not-yet-delivered notification under [id]. */
    fun dismiss(id: String)

    /** Requests macOS authorization on first use or opens notification settings. */
    fun openNotificationSettings()
}

enum class DesktopNotificationPermissionState {
    CHECKING,
    REQUESTING,
    AUTHORIZED,
    DENIED,
    NOT_REQUIRED,
    UNAVAILABLE,
}
