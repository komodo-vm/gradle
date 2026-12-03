package dev.elide.komodo.gradle;

import java.io.File;
import org.gradle.api.GradleException;
import org.gradle.api.Plugin;
import org.gradle.api.Project;
import org.gradle.api.artifacts.component.ModuleComponentIdentifier;
import org.gradle.api.attributes.Usage;
import org.gradle.api.file.FileCollection;
import org.gradle.api.tasks.PathSensitivity;
import org.gradle.api.plugins.JavaPluginExtension;
import org.gradle.jvm.toolchain.JavaToolchainService;
import org.jetbrains.kotlin.gradle.plugin.KotlinPluginWrapperKt;
import org.jetbrains.kotlin.gradle.tasks.KotlinCompile;
import org.jetbrains.kotlin.gradle.tasks.KotlinCompilerExecutionStrategy;

public final class KomodoJvmPlugin implements Plugin<Project> {
    @Override
    public void apply(Project project) {
        project.getPluginManager().apply("org.jetbrains.kotlin.jvm");
        String kgpVersion = KotlinPluginWrapperKt.getKotlinPluginVersion(project);
        if (!kgpVersion.equals("2.4.20")) {
            throw new GradleException("Komodo requires Kotlin Gradle Plugin 2.4.20, found " + kgpVersion);
        }
        var properties = project.getProviders();
        var home = properties.gradleProperty("komodo.home").map(project::file)
                .orElse(properties.provider(() -> {
                    throw new GradleException("Set komodo.home to the Komodo distribution directory containing komodoc");
                }));
        var launcher = project.getExtensions().getByType(JavaToolchainService.class)
                .launcherFor(project.getExtensions().getByType(JavaPluginExtension.class).getToolchain());
        var tests = project.getTasks().register("komodoTest", KomodoTest.class, task -> {
            task.setGroup("verification");
            task.setDescription("Runs Kotlin tests with the Komodo runtime.");
            task.getSources().from(project.fileTree("src/komodoTest/kotlin", tree -> tree.include("**/*.kt")));
            task.getRuntimeHome().convention(project.getLayout().dir(properties.gradleProperty("komodo.runtimeHome")
                    .orElse(properties.gradleProperty("komodo.home")).map(project::file)));
            task.getFrontend().convention("k2");
            task.getJavaLauncher().convention(task.getFrontend().filter("k2"::equals).flatMap(ignored -> launcher));
            task.getPowerAssert().convention(true);
            task.getCoverage().convention(false);
            task.getProfiling().convention(false);
            task.getReportDirectory().convention(project.getLayout().getBuildDirectory().dir("reports/komodoTest"));
        });
        project.getTasks().named("check").configure(check -> check.dependsOn(tests));
        var custom = project.getConfigurations().create("komodoBuildTools");
        custom.setCanBeConsumed(false);
        custom.getAttributes().attribute(Usage.USAGE_ATTRIBUTE,
                project.getObjects().named(Usage.class, Usage.JAVA_RUNTIME));
        custom.setDescription("Complete runtime classpath of an alternative Komodo KotlinToolchains provider");

        var bta = project.getConfigurations().getByName("kotlinBuildToolsApiClasspath");
        FileCollection implementation = bta.getIncoming().artifactView(view -> view.componentFilter(id ->
                id instanceof ModuleComponentIdentifier module
                && module.getGroup().equals("org.jetbrains.kotlin")
                && module.getModule().equals("kotlin-build-tools-impl"))).getFiles();
        var prepare = project.getTasks().register("prepareKomodoBuildTools", PrepareBuildTools.class, task -> {
            task.getImplementationJar().from(implementation);
            task.getCompilerHome().set(home.map(File::getAbsolutePath));
            task.getFallback().set(properties.gradleProperty("komodo.compatibilityFallback").orElse("false"));
            task.getOutputDirectory().set(project.getLayout().getBuildDirectory().dir("komodo/compiler"));
        });
        String backend = properties.gradleProperty("komodo.backend").getOrElse("cli");
        if (!backend.equals("cli") && !backend.equals("provider")) {
            throw new GradleException("komodo.backend must be cli or provider");
        }
        project.getTasks().withType(KotlinCompile.class).configureEach(task -> {
            // These two accessors are KGP-internal. Keep their use here and test against the pinned KGP.
            task.getRunViaBuildToolsApi$kotlin_gradle_plugin_common().set(true);
            task.getRunViaBuildToolsApi$kotlin_gradle_plugin_common().disallowChanges();
            var compiler = task.getDefaultCompilerClasspath$kotlin_gradle_plugin_common();
            if (backend.equals("provider")) {
                compiler.setFrom(custom);
            } else {
                compiler.setFrom(bta.minus(implementation), project.files(prepare).getAsFileTree());
                task.setIncremental(false);
                task.getCompilerExecutionStrategy().set(KotlinCompilerExecutionStrategy.IN_PROCESS);
                task.getInputs().dir(home).withPropertyName("komodoDistribution")
                        .withPathSensitivity(PathSensitivity.RELATIVE);
            }
        });
    }
}
