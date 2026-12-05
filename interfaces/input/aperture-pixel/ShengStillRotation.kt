/* SPDX-License-Identifier: Apache-2.0 */
package androidx.camera.view

import android.view.Surface
import androidx.camera.core.ImageCapture
import java.util.concurrent.Executor

/** The sheng camera reports landscape preview coordinates. Its Aperture JPEGs need +90°. */
private inline fun CameraController.withShengStillRotation(capture: () -> Unit) {
    val still = mImageCapture
    val info = cameraInfo ?: return capture()
    val previous = still.targetRotation
    val desired = (info.getSensorRotationDegrees(previous) + 90) % 360
    val target = (Surface.ROTATION_0..Surface.ROTATION_270).firstOrNull {
        info.getSensorRotationDegrees(it) == desired
    } ?: return capture()
    try {
        still.targetRotation = target
        // takePicture snapshots the rotation on the main thread when it queues the request.
        capture()
    } finally {
        still.targetRotation = previous
    }
}

internal fun CameraController.takeShengPicture(
    output: ImageCapture.OutputFileOptions,
    executor: Executor,
    callback: ImageCapture.OnImageSavedCallback,
) = withShengStillRotation { takePicture(output, executor, callback) }

internal fun CameraController.takeShengPicture(
    raw: ImageCapture.OutputFileOptions,
    jpeg: ImageCapture.OutputFileOptions,
    executor: Executor,
    callback: ImageCapture.OnImageSavedCallback,
) = withShengStillRotation { takePicture(raw, jpeg, executor, callback) }
