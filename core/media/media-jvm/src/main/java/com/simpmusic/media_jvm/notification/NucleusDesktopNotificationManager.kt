/*
 * SimpleMusic - https://github.com/Loukious/SimpleMusic
 * Copyright (C) 2023-present maxrave-dev and contributors
 *
 * Licensed under the GNU General Public License v3.0 with additional terms
 * under section 7 (see the LICENSE file). In short:
 * - Do not use this code in closed-source or non-GPL software. Any software
 *   that includes it and is distributed must be released, with its full
 *   source code, under the GPL v3.
 * - Keep this notice intact and show "Based on SimpleMusic by maxrave-dev"
 *   in the app's About or Credits screen.
 * - Give modified versions a different name, application ID and icon, and do
 *   not use the SimpleMusic name or logo.
 * - Do not use this code to train, fine-tune or evaluate AI models.
 *
 * Violations will be reported, including DMCA takedown notices to the
 * hosting service or app store.
 */

package com.simpmusic.media_jvm.notification

import com.maxrave.domain.notification.DesktopNotificationManager
import com.maxrave.domain.notification.DesktopNotificationPermissionState
import com.maxrave.logger.Logger
import dev.nucleusframework.notification.AuthorizationOption
import dev.nucleusframework.notification.AuthorizationStatus
import dev.nucleusframework.notification.NotificationCenter
import dev.nucleusframework.notification.common.NotificationHandle
import dev.nucleusframework.notification.common.NotificationManager
import dev.nucleusframework.notification.common.NotificationResult
import dev.nucleusframework.notification.common.notification
import java.util.Locale
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.asCoroutineDispatcher
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch

private const val TAG = "DesktopNotificationManager"
private const val MACOS_NOTIFICATION_SETTINGS_URL =
    "x-apple.systempreferences:com.apple.Notifications-Settings.extension"

internal class NucleusDesktopNotificationManager : DesktopNotificationManager {
    private val initialized = AtomicBoolean(false)
    private val platform = DesktopNotificationPlatform.current()
    private val dispatcher =
        Executors
            .newSingleThreadExecutor { runnable ->
                Thread(runnable, "Desktop-Notification-Thread").apply { isDaemon = true }
            }.asCoroutineDispatcher()
    private val scope = CoroutineScope(dispatcher + SupervisorJob())

    private val _permissionState =
        MutableStateFlow(DesktopNotificationPermissionState.CHECKING)
    override val permissionState: StateFlow<DesktopNotificationPermissionState> =
        _permissionState

    /** Native handles and pending work are confined to [dispatcher]. */
    private val handles = mutableMapOf<String, NotificationHandle>()
    private val pendingNotifications = linkedMapOf<String, PendingNotification>()
    private var permissionRequestInFlight = false

    override fun initialize() {
        if (!initialized.compareAndSet(false, true)) return
        scope.launch {
            NotificationManager.initialize()
            if (!NotificationManager.isAvailable()) {
                _permissionState.value = DesktopNotificationPermissionState.UNAVAILABLE
                pendingNotifications.clear()
                Logger.w(TAG, "Desktop notifications unavailable on this platform/session")
                return@launch
            }

            when (platform) {
                DesktopNotificationPlatform.MACOS -> queryMacPermission()
                DesktopNotificationPlatform.WINDOWS,
                DesktopNotificationPlatform.LINUX,
                -> {
                    _permissionState.value = DesktopNotificationPermissionState.NOT_REQUIRED
                    flushPendingNotifications()
                }
                DesktopNotificationPlatform.OTHER -> {
                    _permissionState.value = DesktopNotificationPermissionState.UNAVAILABLE
                    pendingNotifications.clear()
                }
            }
        }
    }

    override fun refreshPermission() {
        if (platform != DesktopNotificationPlatform.MACOS) return
        initialize()
        scope.launch {
            queryMacPermission()
        }
    }

    override fun post(
        id: String,
        title: String,
        message: String,
    ) {
        require(id.isNotBlank()) { "Notification id must not be blank" }
        initialize()
        scope.launch {
            val pending = PendingNotification(title = title, message = message)
            when (_permissionState.value) {
                DesktopNotificationPermissionState.AUTHORIZED,
                DesktopNotificationPermissionState.NOT_REQUIRED,
                -> postNow(id, pending)
                DesktopNotificationPermissionState.CHECKING,
                DesktopNotificationPermissionState.REQUESTING,
                -> pendingNotifications[id] = pending
                DesktopNotificationPermissionState.DENIED,
                DesktopNotificationPermissionState.UNAVAILABLE,
                -> Unit
            }
        }
    }

    override fun dismiss(id: String) {
        scope.launch {
            pendingNotifications.remove(id)
            handles.remove(id)?.let { handle ->
                runCatching { handle.dismiss() }
                    .onFailure { Logger.w(TAG, "Could not dismiss notification '$id': ${it.message}") }
            }
        }
    }

    override fun openNotificationSettings() {
        if (platform != DesktopNotificationPlatform.MACOS) return
        initialize()
        scope.launch { queryMacPermission(userRequested = true) }
    }

    private fun queryMacPermission(userRequested: Boolean = false) {
        NotificationCenter.getNotificationSettings { settings ->
            scope.launch {
                if (permissionRequestInFlight) return@launch
                when (settings.authorizationStatus) {
                    AuthorizationStatus.NOT_DETERMINED if userRequested -> requestMacPermission()
                    AuthorizationStatus.NOT_DETERMINED,
                    AuthorizationStatus.DENIED,
                    -> {
                        _permissionState.value = DesktopNotificationPermissionState.DENIED
                        pendingNotifications.clear()
                        if (userRequested) openMacNotificationSettings()
                    }
                    AuthorizationStatus.AUTHORIZED,
                    AuthorizationStatus.PROVISIONAL,
                    AuthorizationStatus.EPHEMERAL,
                    -> {
                        _permissionState.value = DesktopNotificationPermissionState.AUTHORIZED
                        flushPendingNotifications()
                        if (userRequested) openMacNotificationSettings()
                    }
                }
            }
        }
    }

    private fun requestMacPermission() {
        permissionRequestInFlight = true
        _permissionState.value = DesktopNotificationPermissionState.REQUESTING
        NotificationCenter.requestAuthorization(
            setOf(AuthorizationOption.ALERT, AuthorizationOption.SOUND),
        ) { _, error ->
            scope.launch {
                permissionRequestInFlight = false
                if (error != null) {
                    Logger.w(TAG, "Could not request notification permission: " + error)
                }
                queryMacPermission()
            }
        }
    }

    private fun openMacNotificationSettings() {
        runCatching {
            ProcessBuilder("open", MACOS_NOTIFICATION_SETTINGS_URL).start()
        }.onFailure {
            Logger.w(TAG, "Could not open macOS notification settings: " + it.message)
        }
    }

    private fun flushPendingNotifications() {
        if (pendingNotifications.isEmpty()) return
        val pending = pendingNotifications.toMap()
        pendingNotifications.clear()
        pending.forEach { (id, request) -> postNow(id, request) }
    }

    private fun postNow(
        id: String,
        request: PendingNotification,
    ) {
        handles.remove(id)?.let { oldHandle -> runCatching { oldHandle.dismiss() } }
        when (
            val result =
                notification(
                    title = request.title,
                    message = request.message,
                ).send()
        ) {
            is NotificationResult.Success -> {
                handles[id] = result.handle
                Logger.d(TAG, "Posted notification '$id': ${request.title}")
            }
            is NotificationResult.Failure -> {
                Logger.w(TAG, "Notification '$id' rejected: ${result.reason}")
            }
        }
    }

    private data class PendingNotification(
        val title: String,
        val message: String,
    )
}

private enum class DesktopNotificationPlatform {
    MACOS,
    WINDOWS,
    LINUX,
    OTHER,
    ;

    companion object {
        fun current(): DesktopNotificationPlatform {
            val osName = System.getProperty("os.name", "").lowercase(Locale.ENGLISH)
            return when {
                osName.contains("mac") || osName.contains("darwin") -> MACOS
                osName.contains("win") -> WINDOWS
                osName.contains("nux") || osName.contains("nix") || osName.contains("aix") -> LINUX
                else -> OTHER
            }
        }
    }
}
