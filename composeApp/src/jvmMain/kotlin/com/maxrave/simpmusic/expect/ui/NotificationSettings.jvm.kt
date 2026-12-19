package com.maxrave.simpmusic.expect.ui

import androidx.compose.runtime.Composable
import com.maxrave.domain.notification.DesktopNotificationManager
import org.koin.compose.koinInject

@Composable
actual fun rememberNotificationSettingsAction(): (() -> Unit)? {
    if (!System.getProperty("os.name", "").contains("Mac", ignoreCase = true)) return null
    val manager: DesktopNotificationManager = koinInject()
    return manager::openNotificationSettings
}
