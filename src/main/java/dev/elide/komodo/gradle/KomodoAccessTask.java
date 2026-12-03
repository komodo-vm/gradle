package dev.elide.komodo.gradle;

import java.io.IOException;
import java.nio.file.Files;
import java.util.List;
import java.util.Objects;
import javax.inject.Inject;
import org.gradle.api.DefaultTask;
import org.gradle.api.provider.ListProperty;
import org.gradle.api.tasks.Input;
import org.gradle.api.tasks.TaskAction;
import org.gradle.api.tasks.UntrackedTask;
import org.gradle.process.ExecOperations;

@UntrackedTask(because = "Access is per user and installation checks the shared, digest-keyed cache under a lock")
public abstract class KomodoAccessTask extends DefaultTask {
    @Input public abstract ListProperty<String> getArguments();
    @Inject protected abstract ExecOperations getExecOperations();

    @TaskAction public void runAccessTool() throws IOException {
        var dir = Files.createTempDirectory("gradle-komodo-access-");
        var resources = List.of("cloud_access.py", "provision.py");
        try {
            for (String name : resources) {
                var path = "/dev/elide/komodo/access/" + name;
                try (var stream = Objects.requireNonNull(KomodoAccessTask.class.getResourceAsStream(path))) {
                    Files.copy(stream, dir.resolve(name));
                }
            }
            getExecOperations().exec(spec -> {
                spec.executable("python3");
                spec.args("-E", "-s", "-B", dir.resolve("provision.py").toString());
                spec.args(getArguments().get());
            });
        } finally {
            for (String name : resources) Files.deleteIfExists(dir.resolve(name));
            Files.deleteIfExists(dir);
        }
    }
}
