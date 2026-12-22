package app.jobhunt.agent

import android.annotation.SuppressLint
import android.content.ActivityNotFoundException
import android.content.Intent
import android.graphics.Color
import android.net.Uri
import android.os.Bundle
import android.os.Environment
import android.util.Log
import android.view.Gravity
import android.view.View
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.TextView
import androidx.activity.ComponentActivity
import androidx.activity.OnBackPressedCallback
import androidx.activity.result.contract.ActivityResultContracts
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import java.io.File
import kotlin.concurrent.thread

/**
 * Hosts the same local Python service + React UI as the desktop app.
 * The service listens only on 127.0.0.1 with a random port and per-launch token.
 */
class MainActivity : ComponentActivity() {
    private lateinit var webView: WebView
    private lateinit var splash: LinearLayout
    private lateinit var status: TextView
    private var fileCallback: ValueCallback<Array<Uri>>? = null

    private val pickFile = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
        fileCallback?.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(result.resultCode, result.data))
        fileCallback = null
    }

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val root = FrameLayout(this).apply { setBackgroundColor(Color.parseColor("#0F1115")) }

        webView = WebView(this).apply {
            visibility = View.INVISIBLE
            setBackgroundColor(Color.parseColor("#0F1115"))
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.allowFileAccess = false
            settings.allowContentAccess = true
            settings.setSupportMultipleWindows(false)  // target=_blank → same view → handed to the browser below
            webViewClient = object : WebViewClient() {
                override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                    val uri = request.url
                    if (uri.host == "127.0.0.1" && uri.scheme == "http") return false
                    openExternally(uri)
                    return true
                }
                override fun onPageFinished(view: WebView, url: String) {
                    view.visibility = View.VISIBLE
                    splash.visibility = View.GONE
                }
            }
            webChromeClient = object : WebChromeClient() {
                override fun onShowFileChooser(view: WebView, callback: ValueCallback<Array<Uri>>, params: FileChooserParams): Boolean {
                    fileCallback?.onReceiveValue(null)
                    fileCallback = callback
                    return try {
                        pickFile.launch(params.createIntent().addCategory(Intent.CATEGORY_OPENABLE))
                        true
                    } catch (e: ActivityNotFoundException) {
                        fileCallback = null
                        false
                    }
                }
            }
        }

        status = TextView(this).apply {
            setText(R.string.starting)
            setTextColor(Color.parseColor("#B4B9CB"))
            textSize = 15f
            gravity = Gravity.CENTER
            setPadding(48, 32, 48, 0)
        }
        splash = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            addView(ProgressBar(this@MainActivity))
            addView(status)
        }
        root.addView(webView, FrameLayout.LayoutParams(-1, -1))
        root.addView(splash, FrameLayout.LayoutParams(-1, -1))
        setContentView(root)

        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                if (webView.canGoBack()) webView.goBack() else moveTaskToBack(true)
            }
        })

        startService()
    }

    private fun startService() {
        val dataDir = File(filesDir, "jobhunt").absolutePath
        val exportDir = getExternalFilesDir(Environment.DIRECTORY_DOCUMENTS)?.absolutePath ?: ""
        thread(name = "jobhunt-python-start") {
            try {
                if (!Python.isStarted()) Python.start(AndroidPlatform(applicationContext))
                val res = Python.getInstance().getModule("jobagent.android_entry")
                    .callAttr("start", dataDir, exportDir).toString()
                val (port, token) = res.split("|", limit = 2)
                Log.i(TAG, "Local service ready on 127.0.0.1:$port")
                runOnUiThread { webView.loadUrl("http://127.0.0.1:$port/?token=$token") }
            } catch (e: Throwable) {
                Log.e(TAG, "Failed to start local service", e)
                runOnUiThread { status.text = getString(R.string.start_failed) + "\n\n" + (e.message ?: e.toString()) }
            }
        }
    }

    private fun openExternally(uri: Uri) {
        try {
            startActivity(Intent(Intent.ACTION_VIEW, uri).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        } catch (e: ActivityNotFoundException) {
            Log.w(TAG, "No app can open $uri")
        }
    }

    companion object { private const val TAG = "JobHuntAgent" }
}
