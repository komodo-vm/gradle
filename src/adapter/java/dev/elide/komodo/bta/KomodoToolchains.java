package dev.elide.komodo.bta;

import java.io.*;
import java.nio.file.Path;
import org.jetbrains.kotlin.buildtools.api.*;
import org.jetbrains.kotlin.buildtools.api.jvm.operations.JvmCompilationOperation;
import org.jetbrains.kotlin.buildtools.internal.KotlinToolchainsImpl;

/** Keep KGP's operation builders, options and auxiliary operations from the matching BTA release. */
public final class KomodoToolchains implements KotlinToolchains {
    private final KotlinToolchains stock = new KotlinToolchainsImpl();
    private final Path home;
    private final boolean fallback;

    public KomodoToolchains() throws IOException {
        try (var data = new DataInputStream(getClass().getResourceAsStream("/komodo/compiler-settings"))) {
            home = Path.of(data.readUTF());
            fallback = data.readBoolean();
        }
    }

    @Override public <T extends Toolchain> T getToolchain(Class<T> type) { return stock.getToolchain(type); }
    @Override public ExecutionPolicy.InProcess createInProcessExecutionPolicy() { return stock.createInProcessExecutionPolicy(); }
    @Override public ExecutionPolicy.WithDaemon.Builder daemonExecutionPolicyBuilder() { return stock.daemonExecutionPolicyBuilder(); }
    @Override public String getCompilerVersion() { return stock.getCompilerVersion(); }

    @Override public BuildSession createBuildSession() {
        var delegate = stock.createBuildSession();
        return new BuildSession() {
            @Override public KotlinToolchains getKotlinToolchains() { return KomodoToolchains.this; }
            @Override public ProjectId getProjectId() { return delegate.getProjectId(); }
            @Override public void close() { delegate.close(); }
            @Override public <R> R executeOperation(BuildOperation<R> operation) {
                return executeOperation(operation, createInProcessExecutionPolicy(), null);
            }

            @Override @SuppressWarnings("unchecked")
            public <R> R executeOperation(BuildOperation<R> operation, ExecutionPolicy policy, KotlinLogger log) {
                if (operation instanceof JvmCompilationOperation compile) {
                    var request = new CliCompilation(home, compile);
                    String reason = request.unsupported(policy);
                    if (reason == null) {
                        report(log, "Komodo compile " + request.module);
                        return (R) request.run(log);
                    }
                    if (!fallback) throw new IllegalArgumentException("Komodo: " + reason
                            + ". Set komodo.compatibilityFallback=true to allow stock Kotlin for this request.");
                    report(log, "Komodo compatibility fallback: " + reason);
                }
                return delegate.executeOperation(operation, policy, log);
            }
        };
    }

    private static void report(KotlinLogger logger, String message) {
        if (logger == null) System.err.println(message);
        else logger.lifecycle(message);
    }
}
