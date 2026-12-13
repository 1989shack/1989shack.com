package com.shack1989.app

// 1989shack Inc. — GAIHP
// Owner: Martin M Sheriff, CEO 1989shack Inc. — GAIHP
// WebView wrapper — loads CLOUD site only, NOT localhost
// Memorial is NOT included — NOT READY TO SHARE

import android.os.Bundle
import android.webkit.WebView
import android.webkit.WebViewClient
import android.view.View
import android.widget.ProgressBar
import androidx.appcompat.app.AppCompatActivity

class MainActivity : AppCompatActivity() {

    private lateinit var webView: WebView
    private lateinit var progressBar: ProgressBar

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)

        webView = findViewById(R.id.webView)
        progressBar = findViewById(R.id.progressBar)

        webView.settings.javaScriptEnabled = true
        webView.settings.domStorageEnabled = true

        // ALWAYS cloud — never localhost
        webView.webViewClient = object : WebViewClient() {
            override fun onPageFinished(view: WebView?, url: String?) {
                progressBar.visibility = View.GONE
            }
        }

        // If no internet, show generic message — do NOT fallback to localhost
        webView.loadUrl("https://1989shack.com")
    }

    // Back button goes back in WebView, not close app
    override fun onBackPressed() {
        if (webView.canGoBack()) {
            webView.goBack()
        } else {
            super.onBackPressed()
        }
    }
}