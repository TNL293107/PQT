using PersonalQuant.Application.Research;
using PersonalQuant.Cli.CommandLine;
using PersonalQuant.Cli.Commands;
using PersonalQuant.Domain.Research;
using PersonalQuant.UnitTests.Cli.Fakes;

namespace PersonalQuant.UnitTests.Cli;

/// <summary>
/// Verifies the operator's way of queuing research for the quant worker.
/// </summary>
public sealed class ResearchCommandsTests
{
    private static readonly DateTimeOffset Now = new(2026, 10, 11, 4, 0, 0, TimeSpan.Zero);

    [Fact]
    public async Task A_submission_reaches_the_service_with_what_was_typed()
    {
        var harness = new Harness();

        var code = await harness.RunAsync(
            "research", "submit", "momentum-slice",
            "--dataset", "3856e4ce77841c1a",
            "--version", "3",
            "--quantiles", "5",
            "--rebalance-every", "10");

        Assert.Equal(ExitCode.Ok, code);
        Assert.Equal(new MomentumSliceRequest("3856e4ce77841c1a", 3, 5, 10), harness.Jobs.LastRequest);
        Assert.Contains("queued", harness.Result, StringComparison.Ordinal);
    }

    [Fact]
    public async Task Without_a_version_the_latest_build_is_left_to_the_worker()
    {
        var harness = new Harness();

        await harness.RunAsync("research", "submit", "momentum-slice", "--dataset", "3856e4ce77841c1a");

        Assert.Equal(new MomentumSliceRequest("3856e4ce77841c1a"), harness.Jobs.LastRequest);
        Assert.Contains("latest build", harness.Result, StringComparison.Ordinal);
    }

    [Fact]
    public async Task A_refused_submission_says_why_and_exits_non_zero()
    {
        var harness = new Harness();
        harness.Jobs.RefuseWith("Dataset 3856e4ce77841c1a has no build. Export it first.");

        var code = await harness.RunAsync(
            "research", "submit", "momentum-slice", "--dataset", "3856e4ce77841c1a");

        Assert.Equal(ExitCode.Refused, code);
        Assert.Contains("Export it first", harness.Problems, StringComparison.Ordinal);
    }

    [Fact]
    public async Task A_failed_job_is_shown_with_its_error_and_exits_non_zero()
    {
        // So a script can wait on a job and tell success from failure by the
        // exit code alone.
        var harness = new Harness();
        var job = ResearchJob.Submit("momentum_slice", "{}", Now);
        harness.Jobs.Hold(job, ResearchJobStatus.Failed, "dataset not found");

        var code = await harness.RunAsync("research", "show", job.Id.ToString());

        Assert.Equal(ExitCode.Refused, code);
        Assert.Contains("dataset not found", harness.Result, StringComparison.Ordinal);
        Assert.Contains("failed", harness.Result, StringComparison.Ordinal);
    }

    [Fact]
    public async Task An_experiment_and_its_hypothesis_reach_the_service()
    {
        var harness = new Harness();

        await harness.RunAsync(
            "research", "submit", "momentum-slice", "--dataset", "3856e4ce77841c1a",
            "--experiment", "momentum-vn30", "--hypothesis", "12-1 ranks VN30");

        Assert.Equal("momentum-vn30", harness.Jobs.LastRequest!.Experiment);
        Assert.Equal("12-1 ranks VN30", harness.Jobs.LastRequest.Hypothesis);
    }

    [Fact]
    public async Task A_reproduction_is_queued_for_a_recorded_run()
    {
        var harness = new Harness();
        var run = Guid.NewGuid();

        var code = await harness.RunAsync("research", "reproduce", run.ToString());

        Assert.Equal(ExitCode.Ok, code);
        Assert.Equal(run, harness.Jobs.LastReproduction);
        Assert.Contains("diffs the metrics", harness.Result, StringComparison.Ordinal);
    }

    [Fact]
    public async Task No_recorded_runs_says_so()
    {
        var harness = new Harness();

        var code = await harness.RunAsync("research", "runs");

        Assert.Equal(ExitCode.Ok, code);
        Assert.Contains("No research runs", harness.Result, StringComparison.Ordinal);
    }

    [Fact]
    public async Task An_empty_queue_says_so()
    {
        var harness = new Harness();

        var code = await harness.RunAsync("research", "list");

        Assert.Equal(ExitCode.Ok, code);
        Assert.Contains("No research jobs", harness.Result, StringComparison.Ordinal);
    }

    [Theory]
    [InlineData("research", "submit", "--dataset", "3856e4ce77841c1a")]
    [InlineData("research", "submit", "momentum-slice")]
    [InlineData("research", "submit", "momentum-slice", "--dataset", "x", "--quantiles", "ten")]
    [InlineData("research", "submit", "other-thing", "--dataset", "x")]
    [InlineData("research", "show", "not-a-guid")]
    [InlineData("research", "run", "not-a-guid")]
    [InlineData("research", "reproduce")]
    [InlineData("research", "rerun")]
    public async Task A_command_line_the_operator_got_wrong_never_reaches_the_deployment(
        params string[] args)
    {
        var harness = Harness.WithNothingConstructible();

        var code = await harness.RunAsync(args);

        Assert.Equal(ExitCode.Usage, code);
        Assert.NotEmpty(harness.Problems);
    }

    // --- Sprint 11.5 acceptance (QA + QC, written before the code) -----------

    [Fact]
    public async Task A_factor_evaluation_submission_reaches_the_service_with_what_was_typed()
    {
        var harness = new Harness();

        var code = await harness.RunAsync(
            "research", "submit", "factor-evaluation",
            "--dataset", "fedcba9876543210",
            "--version", "1",
            "--feature", "momentum_3_0",
            "--transform", "raw",
            "--quantiles", "5",
            "--decay-horizons", "3,6",
            "--experiment", "acceptance");

        Assert.Equal(ExitCode.Ok, code);
        Assert.Equal(
            new FactorEvaluationRequest(
                "fedcba9876543210",
                Version: 1,
                Feature: "momentum_3_0",
                TransformVersion: "raw",
                Quantiles: 5,
                DecayHorizons: [3, 6],
                Experiment: "acceptance"),
            harness.Jobs.LastEvaluation);
        Assert.Contains("queued", harness.Result, StringComparison.Ordinal);
    }

    [Fact]
    public async Task A_factor_correlation_submission_reaches_the_service_with_what_was_typed()
    {
        var harness = new Harness();

        var code = await harness.RunAsync(
            "research", "submit", "factor-correlation",
            "--dataset", "fedcba9876543210", "--transform", "raw", "--experiment", "acceptance");

        Assert.Equal(ExitCode.Ok, code);
        Assert.Equal(
            new FactorCorrelationRequest("fedcba9876543210", TransformVersion: "raw", Experiment: "acceptance"),
            harness.Jobs.LastCorrelation);
    }

    [Theory]
    [InlineData("research", "submit", "factor-evaluation", "--dataset", "fedcba9876543210", "--transform", "raw")]
    [InlineData("research", "submit", "factor-evaluation", "--dataset", "fedcba9876543210", "--feature", "size", "--transform", "raw", "--decay-horizons", "3,x")]
    [InlineData("research", "submit", "factor-correlation", "--dataset", "fedcba9876543210", "--transform", "raw", "--feature", "size")]
    public async Task A_factor_command_line_the_operator_got_wrong_never_reaches_the_service(params string[] args)
    {
        var harness = Harness.WithNothingConstructible();

        var code = await harness.RunAsync(args);

        Assert.Equal(ExitCode.Usage, code);
    }

    // --- The calibration job kind (sprint 11.1): QA + QC, before the code ---

    [Fact]
    public async Task A_calibration_submission_reaches_the_service_with_what_was_typed()
    {
        var harness = new Harness();

        var code = await harness.RunAsync(
            "research", "submit", "calibration",
            "--dataset", "0a1b2c3d4e5f6a7b",
            "--version", "1",
            "--feature", "momentum_3_0",
            "--transform", "raw",
            "--quantiles", "3",
            "--cost-model", "v1",
            "--buy-fee", "0.0015",
            "--sell-fee", "0.0016",
            "--sell-tax", "0.001",
            "--spread", "0.0012",
            "--slippage", "0.0007",
            "--experiment", "acceptance");

        Assert.Equal(ExitCode.Ok, code);
        Assert.Equal(
            new CalibrationRequest(
                "0a1b2c3d4e5f6a7b",
                Version: 1,
                Feature: "momentum_3_0",
                TransformVersion: "raw",
                Quantiles: 3,
                CostModelVersion: "v1",
                BuyFee: 0.0015m,
                SellFee: 0.0016m,
                SellTax: 0.001m,
                Spread: 0.0012m,
                Slippage: 0.0007m,
                Experiment: "acceptance"),
            harness.Jobs.LastCalibration);
        Assert.Contains("queued", harness.Result, StringComparison.Ordinal);
    }

    [Theory]
    [InlineData("research", "submit", "calibration", "--dataset", "0a1b2c3d4e5f6a7b", "--transform", "raw", "--cost-model", "v1", "--buy-fee", "0.0015", "--sell-fee", "0.0015", "--sell-tax", "0.001", "--spread", "0.001", "--slippage", "0")]
    [InlineData("research", "submit", "calibration", "--dataset", "0a1b2c3d4e5f6a7b", "--feature", "size", "--transform", "raw", "--cost-model", "v1", "--buy-fee", "x", "--sell-fee", "0.0015", "--sell-tax", "0.001", "--spread", "0.001", "--slippage", "0")]
    [InlineData("research", "submit", "calibration", "--dataset", "0a1b2c3d4e5f6a7b", "--feature", "size", "--transform", "raw", "--cost-model", "v1", "--buy-fee", "0.0015", "--sell-fee", "0.0015", "--sell-tax", "0.001", "--spread", "0.001")]
    public async Task A_calibration_command_line_the_operator_got_wrong_never_reaches_the_service(params string[] args)
    {
        var harness = Harness.WithNothingConstructible();

        var code = await harness.RunAsync(args);

        Assert.Equal(ExitCode.Usage, code);
    }

    [Fact]
    public async Task A_backtest_submission_reaches_the_service_with_what_was_typed()
    {
        var harness = new Harness();

        var code = await harness.RunAsync(
            "research", "submit", "backtest",
            "--dataset", "c0ffee0123456789",
            "--version", "1",
            "--feature", "momentum_3_0",
            "--transform", "raw",
            "--quantiles", "3",
            "--participation", "0.1",
            "--capital", "100000000",
            "--buy-fee", "0.0015",
            "--sell-fee", "0.0016",
            "--sell-tax", "0.001",
            "--spread", "0.0012",
            "--slippage", "0.0007",
            "--exclude", "fff, bbb");

        Assert.Equal(ExitCode.Ok, code);
        Assert.Equal(
            new BacktestRequest(
                "c0ffee0123456789",
                Version: 1,
                Feature: "momentum_3_0",
                TransformVersion: "raw",
                Quantiles: 3,
                Participation: 0.1m,
                InitialCapital: 100_000_000m,
                BuyFee: 0.0015m,
                SellFee: 0.0016m,
                SellTax: 0.001m,
                Spread: 0.0012m,
                Slippage: 0.0007m,
                Exclude: ["FFF", "BBB"]),
            harness.Jobs.LastBacktest);
        Assert.Contains("queued", harness.Result, StringComparison.Ordinal);
    }

    [Fact]
    public async Task An_experiment_registration_reaches_the_service_with_what_was_typed()
    {
        var harness = new Harness();

        var code = await harness.RunAsync(
            "research", "experiment", "register",
            "--name", "backtest/c0ffee0123456789/top_quantile",
            "--holdout", "6",
            "--params", """{"regime_lookback":60}""");

        Assert.Equal(ExitCode.Ok, code);
        Assert.Equal(
            ("backtest/c0ffee0123456789/top_quantile", 6, """{"regime_lookback":60}"""),
            harness.Jobs.LastRegistration);
        Assert.Contains("pre-registered", harness.Result, StringComparison.Ordinal);
    }

    [Theory]
    [InlineData("research", "experiment", "register", "--holdout", "8", "--params", "{}")]
    [InlineData("research", "experiment", "register", "--name", "x", "--params", "{}")]
    [InlineData("research", "experiment", "register", "--name", "x", "--holdout", "8")]
    [InlineData("research", "experiment", "register", "--name", "x", "--holdout", "eight", "--params", "{}")]
    [InlineData("research", "experiment", "--name", "x", "--holdout", "8", "--params", "{}")]
    [InlineData("research", "experiment", "register", "--name", "x", "--holdout", "8", "--params", "{}", "--hypothesis", "y")]
    public async Task A_registration_missing_or_malformed_is_a_usage_error(params string[] args)
    {
        var harness = new Harness();

        Assert.Equal(ExitCode.Usage, await harness.RunAsync(args));
        Assert.Null(harness.Jobs.LastRegistration);
    }

    [Fact]
    public async Task A_registration_the_service_refuses_is_reported_as_refused()
    {
        var harness = new Harness();
        harness.Jobs.RefuseWith("Experiment 'x' already fixed its holdout.");

        var code = await harness.RunAsync(
            "research", "experiment", "register", "--name", "x", "--holdout", "8", "--params", "{}");

        Assert.Equal(ExitCode.Refused, code);
    }

    [Fact]
    public async Task A_validation_submission_reaches_the_service_with_what_was_typed()
    {
        var harness = new Harness();

        var code = await harness.RunAsync(
            "research", "submit", "validation", "--experiment", "backtest/c0ffee0123456789/top_quantile", "--method", "pbo");

        Assert.Equal(ExitCode.Ok, code);
        Assert.Equal(new ValidationRequest("backtest/c0ffee0123456789/top_quantile", "pbo"), harness.Jobs.LastValidation);
        Assert.Contains("validation/backtest/c0ffee0123456789/top_quantile", harness.Result, StringComparison.Ordinal);
    }

    [Theory]
    [InlineData("research", "submit", "validation", "--method", "pbo")]
    [InlineData("research", "submit", "validation", "--experiment", "x")]
    [InlineData("research", "submit", "validation", "--experiment", "x", "--method", "pbo", "--holdout", "8")]
    public async Task A_validation_missing_an_option_is_a_usage_error(params string[] args)
    {
        var harness = new Harness();

        Assert.Equal(ExitCode.Usage, await harness.RunAsync(args));
        Assert.Null(harness.Jobs.LastValidation);
    }

    [Fact]
    public async Task A_validation_the_service_refuses_is_reported_as_refused()
    {
        var harness = new Harness();
        harness.Jobs.RefuseWith("not pre-registered");

        Assert.Equal(
            ExitCode.Refused,
            await harness.RunAsync("research", "submit", "validation", "--experiment", "x", "--method", "oos"));
    }

    [Theory]
    // No --feature.
    [InlineData("research", "submit", "backtest", "--dataset", "c0ffee0123456789", "--transform", "raw", "--participation", "0.1", "--capital", "100000000", "--buy-fee", "0.0015", "--sell-fee", "0.0016", "--sell-tax", "0.001", "--spread", "0.0012", "--slippage", "0.0007")]
    // No --capital: lots make the result depend on it, so it is never defaulted.
    [InlineData("research", "submit", "backtest", "--dataset", "c0ffee0123456789", "--feature", "size", "--transform", "raw", "--participation", "0.1", "--buy-fee", "0.0015", "--sell-fee", "0.0016", "--sell-tax", "0.001", "--spread", "0.0012", "--slippage", "0.0007")]
    // --exclude without its tickers.
    [InlineData("research", "submit", "backtest", "--dataset", "c0ffee0123456789", "--feature", "size", "--transform", "raw", "--participation", "0.1", "--capital", "100000000", "--buy-fee", "0.0015", "--sell-fee", "0.0016", "--sell-tax", "0.001", "--spread", "0.0012", "--slippage", "0.0007", "--exclude")]
    // No --slippage: a missing fee is not a zero fee.
    [InlineData("research", "submit", "backtest", "--dataset", "c0ffee0123456789", "--feature", "size", "--transform", "raw", "--participation", "0.1", "--capital", "100000000", "--buy-fee", "0.0015", "--sell-fee", "0.0016", "--sell-tax", "0.001", "--spread", "0.0012")]
    // A figure that is not a number.
    [InlineData("research", "submit", "backtest", "--dataset", "c0ffee0123456789", "--feature", "size", "--transform", "raw", "--participation", "x", "--capital", "100000000", "--buy-fee", "0.0015", "--sell-fee", "0.0016", "--sell-tax", "0.001", "--spread", "0.0012", "--slippage", "0.0007")]
    // An option the kind does not take.
    [InlineData("research", "submit", "backtest", "--dataset", "c0ffee0123456789", "--feature", "size", "--transform", "raw", "--participation", "0.1", "--capital", "100000000", "--buy-fee", "0.0015", "--sell-fee", "0.0016", "--sell-tax", "0.001", "--spread", "0.0012", "--slippage", "0.0007", "--experiment", "mine")]
    public async Task A_backtest_command_line_the_operator_got_wrong_never_reaches_the_service(params string[] args)
    {
        var harness = Harness.WithNothingConstructible();

        var code = await harness.RunAsync(args);

        Assert.Equal(ExitCode.Usage, code);
    }

    private sealed class Harness
    {
        private readonly ResearchCommands _commands;
        private readonly RecordedOutput _output = new();

        public Harness()
            : this(constructible: true)
        {
        }

        private Harness(bool constructible)
        {
            _commands = constructible
                ? new ResearchCommands(new Lazy<IResearchJobService>(() => Jobs), _output.Output)
                : new ResearchCommands(Unreachable.Service<IResearchJobService>(), _output.Output);
        }

        public FakeResearchJobService Jobs { get; } = new();

        public string Result => _output.Result;

        public string Problems => _output.Problems;

        public static Harness WithNothingConstructible() => new(constructible: false);

        public async Task<int> RunAsync(params string[] args)
        {
            Assert.True(CommandArguments.TryParse(args, out var command, out var problem), problem);

            return await _commands.RunAsync(command, TestContext.Current.CancellationToken);
        }
    }

    private sealed class FakeResearchJobService : IResearchJobService
    {
        private readonly List<ResearchJob> _held = [];
        private string? _refusal;

        public MomentumSliceRequest? LastRequest { get; private set; }

        public FactorEvaluationRequest? LastEvaluation { get; private set; }

        public FactorCorrelationRequest? LastCorrelation { get; private set; }

        public CalibrationRequest? LastCalibration { get; private set; }

        public BacktestRequest? LastBacktest { get; private set; }

        public ValidationRequest? LastValidation { get; private set; }

        public Guid? LastReproduction { get; private set; }

        public (string Name, int Holdout, string Parameters)? LastRegistration { get; private set; }

        public void RefuseWith(string reason) => _refusal = reason;

        public void Hold(ResearchJob job, ResearchJobStatus status, string? error)
        {
            // The worker's transitions are SQL, not domain methods; a test that
            // needs a finished job sets the fields the way a row read back would.
            typeof(ResearchJob).GetProperty(nameof(ResearchJob.Status))!.SetValue(job, status);
            typeof(ResearchJob).GetProperty(nameof(ResearchJob.Error))!.SetValue(job, error);
            typeof(ResearchJob).GetProperty(nameof(ResearchJob.FinishedAtUtc))!.SetValue(job, Now);
            _held.Add(job);
        }

        public Task<ResearchJobSubmission> SubmitMomentumSliceAsync(
            MomentumSliceRequest request,
            CancellationToken cancellationToken = default)
        {
            LastRequest = request;

            return Task.FromResult(
                _refusal is { } reason
                    ? new ResearchJobSubmission(null, reason)
                    : new ResearchJobSubmission(ResearchJob.Submit("momentum_slice", "{}", Now), null));
        }

        public Task<ResearchJobSubmission> SubmitFactorEvaluationAsync(
            FactorEvaluationRequest request,
            CancellationToken cancellationToken = default)
        {
            LastEvaluation = request;

            return Task.FromResult(
                _refusal is { } reason
                    ? new ResearchJobSubmission(null, reason)
                    : new ResearchJobSubmission(ResearchJob.Submit("factor_evaluation", "{}", Now), null));
        }

        public Task<ResearchJobSubmission> SubmitBacktestAsync(
            BacktestRequest request,
            CancellationToken cancellationToken = default)
        {
            LastBacktest = request;

            return Task.FromResult(
                _refusal is { } reason
                    ? new ResearchJobSubmission(null, reason)
                    : new ResearchJobSubmission(ResearchJob.Submit("backtest", "{}", Now), null));
        }

        public Task<ExperimentRegistration> RegisterExperimentAsync(
            string name,
            int holdoutPeriods,
            string parameters,
            CancellationToken cancellationToken = default)
        {
            LastRegistration = (name, holdoutPeriods, parameters);

            return Task.FromResult(
                _refusal is { } reason
                    ? new ExperimentRegistration(null, reason)
                    : new ExperimentRegistration(Experiment.Define(name, null, Now), null));
        }

        public Task<ResearchJobSubmission> SubmitValidationAsync(
            ValidationRequest request,
            CancellationToken cancellationToken = default)
        {
            LastValidation = request;

            return Task.FromResult(
                _refusal is { } reason
                    ? new ResearchJobSubmission(null, reason)
                    : new ResearchJobSubmission(ResearchJob.Submit("validation", "{}", Now), null));
        }

        public Task<ResearchJobSubmission> SubmitCalibrationAsync(
            CalibrationRequest request,
            CancellationToken cancellationToken = default)
        {
            LastCalibration = request;

            return Task.FromResult(
                _refusal is { } reason
                    ? new ResearchJobSubmission(null, reason)
                    : new ResearchJobSubmission(ResearchJob.Submit("calibration", "{}", Now), null));
        }

        public Task<ResearchJobSubmission> SubmitFactorCorrelationAsync(
            FactorCorrelationRequest request,
            CancellationToken cancellationToken = default)
        {
            LastCorrelation = request;

            return Task.FromResult(
                _refusal is { } reason
                    ? new ResearchJobSubmission(null, reason)
                    : new ResearchJobSubmission(ResearchJob.Submit("factor_correlation", "{}", Now), null));
        }

        public Task<ResearchJob?> FindAsync(ResearchJobId id, CancellationToken cancellationToken = default) =>
            Task.FromResult(_held.FirstOrDefault(job => job.Id == id));

        public Task<ResearchJobSubmission> SubmitReproductionAsync(
            Guid runId,
            CancellationToken cancellationToken = default)
        {
            LastReproduction = runId;

            return Task.FromResult(
                new ResearchJobSubmission(ResearchJob.Submit("reproduce_run", "{}", Now), null));
        }

        public Task<ResearchRunView?> FindRunAsync(Guid runId, CancellationToken cancellationToken = default) =>
            Task.FromResult<ResearchRunView?>(null);

        public Task<IReadOnlyList<ResearchRunView>> ListRunsAsync(
            string? experimentName,
            int limit,
            CancellationToken cancellationToken = default) =>
            Task.FromResult<IReadOnlyList<ResearchRunView>>([]);

        public Task<IReadOnlyList<ResearchJob>> ListRecentAsync(
            int limit,
            CancellationToken cancellationToken = default) =>
            Task.FromResult<IReadOnlyList<ResearchJob>>(_held);
    }
}
