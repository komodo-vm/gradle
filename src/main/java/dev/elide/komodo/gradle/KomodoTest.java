package dev.elide.komodo.gradle;

import java.io.File;
import java.io.IOException;
import java.io.OutputStream;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.List;
import javax.inject.Inject;
import org.gradle.api.DefaultTask;
import org.gradle.api.GradleException;
import org.gradle.api.file.ConfigurableFileCollection;
import org.gradle.api.file.DirectoryProperty;
import org.gradle.api.provider.Property;
import org.gradle.api.tasks.Classpath;
import org.gradle.api.tasks.IgnoreEmptyDirectories;
import org.gradle.api.tasks.Input;
import org.gradle.api.tasks.InputDirectory;
import org.gradle.api.tasks.InputFiles;
import org.gradle.api.tasks.Nested;
import org.gradle.api.tasks.Optional;
import org.gradle.api.tasks.OutputDirectory;
import org.gradle.api.tasks.PathSensitive;
import org.gradle.api.tasks.PathSensitivity;
import org.gradle.api.tasks.SkipWhenEmpty;
import org.gradle.api.tasks.TaskAction;
import org.gradle.api.tasks.options.Option;
import org.gradle.jvm.toolchain.JavaLauncher;
import org.gradle.process.ExecOperations;
import org.gradle.work.DisableCachingByDefault;

@DisableCachingByDefault(because = "Runtime reports can include absolute source paths")
public abstract class KomodoTest extends DefaultTask {
    @InputFiles @SkipWhenEmpty @IgnoreEmptyDirectories @PathSensitive(PathSensitivity.ABSOLUTE)
    public abstract ConfigurableFileCollection getSources();

    @Optional @InputDirectory @PathSensitive(PathSensitivity.RELATIVE)
    public abstract DirectoryProperty getRuntimeHome();

    @Classpath public abstract ConfigurableFileCollection getTestClasspath();
    @Optional @Nested public abstract Property<JavaLauncher> getJavaLauncher();
    @Option(option = "frontend", description = "Select the K2 or Substrate frontend (k2, substrate).")
    @Input public abstract Property<String> getFrontend();
    @Input public abstract Property<Boolean> getPowerAssert();
    @Option(option = "coverage", description = "Collect LCOV coverage.")
    @Input public abstract Property<Boolean> getCoverage();
    @Option(option = "profiling", description = "Collect a JSON call profile.")
    @Input public abstract Property<Boolean> getProfiling();
    @OutputDirectory public abstract DirectoryProperty getReportDirectory();

    @Inject protected abstract ExecOperations getExecOperations();

    @TaskAction public void runTests() throws IOException {
        var reports = getReportDirectory().get().getAsFile().toPath();
        // A setup failure or a disabled report must never expose results from an earlier suite.
        for (String name : List.of("results.tap", "results.xml", "coverage.info", "profile.json")) {
            Files.deleteIfExists(reports.resolve(name));
        }
        if (!getRuntimeHome().isPresent()) {
            throw new GradleException("Set komodo.runtimeHome or komodo.home to a distribution containing komodo");
        }
        File runtime = getRuntimeHome().file("komodo").get().getAsFile();
        if (!runtime.isFile() || !runtime.canExecute()) {
            throw new GradleException("Missing executable Komodo test runtime: " + runtime);
        }
        String frontend = getFrontend().get();
        if (!List.of("k2", "substrate").contains(frontend)) {
            throw new GradleException("komodoTest frontend must be k2 or substrate");
        }
        var files = getSources().getAsFileTree().getFiles().stream().sorted().toList();
        for (File file : files) {
            if (!file.getName().endsWith(".kt") && !(files.size() == 1 && file.getName().endsWith(".ktir"))) {
                throw new GradleException("komodoTest expects Kotlin sources or a single KTIR archive: " + file);
            }
        }
        var args = new ArrayList<>(List.of("--frontend", frontend, "test", "--tap",
                "--junit-xml", reports.resolve("results.xml").toString()));
        if (!getPowerAssert().get()) args.add("--no-power-assert");
        if (getCoverage().get()) args.addAll(List.of("--lcov", reports.resolve("coverage.info").toString()));
        if (getProfiling().get()) args.addAll(List.of("--profile", reports.resolve("profile.json").toString()));
        if (!getTestClasspath().isEmpty()) args.addAll(List.of("--classpath", getTestClasspath().getAsPath()));
        files.forEach(file -> args.add(file.getAbsolutePath()));
        var tap = reports.resolve("results.tap");
        int status;
        try (var output = Files.newOutputStream(tap)) {
            status = getExecOperations().exec(spec -> {
                spec.executable(runtime);
                spec.args(args);
                if (getJavaLauncher().isPresent()) {
                    spec.environment("JAVA_HOME", getJavaLauncher().get().getMetadata().getInstallationPath().getAsFile());
                }
                // Keep the TAP artifact machine-readable while also streaming progress to Gradle.
                spec.setStandardOutput(new OutputStream() {
                    @Override public void write(int value) throws IOException {
                        output.write(value);
                        System.out.write(value);
                    }
                    @Override public void write(byte[] bytes, int start, int length) throws IOException {
                        output.write(bytes, start, length);
                        System.out.write(bytes, start, length);
                    }
                    @Override public void flush() throws IOException {
                        output.flush();
                        System.out.flush();
                    }
                });
                spec.setIgnoreExitValue(true);
            }).getExitValue();
        }
        if (status != 0) {
            throw new GradleException("komodo test exited with " + status + ". See " + tap);
        }
    }
}
