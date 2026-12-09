function verify_filter
% MATLAB R2025b + Signal Processing Toolbox. Run from any working directory.
% Raw board recordings are inputs. Python results are read only for the final check.
root = fileparts(fileparts(mfilename('fullpath')));
data = fullfile(root,'04_data');
out = fullfile(data,'复算结果');
figures = fullfile(root,'01_report','figures');
fs = 100;
cutoff = [1.5, 0.65];
freq = logspace(log10(0.15),log10(12),400)';
tones = [0.5; 4];
t = (0:24*fs-1)'/fs;
x = 20*sin(2*pi*tones(1)*t) + 8*sin(2*pi*tones(2)*t);
steady = t >= 4;
basis = [sin(2*pi*tones(1)*t), cos(2*pi*tones(1)*t), ...
         sin(2*pi*tones(2)*t), cos(2*pi*tones(2)*t)];
theory = complex(zeros(numel(freq),2));
gain = zeros(2); lag = zeros(2); toneRows = zeros(4,6);
for k=1:numel(cutoff)
    pole = exp(-2*pi*cutoff(k)/fs);
    theory(:,k) = freqz(1-pole,[1,-pole],freq,fs);
    y = filter(1-pole,[1,-pole],x,pole*x(1));
    coeff = basis(steady,:) \ y(steady);
    pair = reshape(coeff,2,[])';
    gain(:,k) = hypot(pair(:,1),pair(:,2))./[20;8];
    lag(:,k) = -atan2(pair(:,2),pair(:,1))./(2*pi*tones)*1000;
    h = freqz(1-pole,[1,-pole],tones,fs);
    toneRows(2*k-1:2*k,:) = [repmat(cutoff(k),2,1),tones,abs(h),gain(:,k), ...
                              -angle(h)./(2*pi*tones)*1000,lag(:,k)];
end
toneTable = array2table(toneRows,'VariableNames',{'cutoff_Hz','input_Hz','analytic_gain', ...
                      'simulated_gain','analytic_phase_delay_ms','simulated_phase_delay_ms'});
writetable(toneTable,fullfile(out,'MATLAB_双频输入.csv'));

index = readtable(fullfile(data,'2026-11-27_试次索引.csv'), ...
    'Encoding','UTF-8','VariableNamingRule','preserve','TextType','string');
index = index(index.("阶段")=="预排扩采" & index.("任务")=="运镜防抖",:);
assert(height(index)==9,'Expected nine planned pan trials.');
rows = zeros(height(index)*2,8);
ids = strings(size(rows,1),1);
sizes = [64 128 256];
windowError = zeros(height(index),2,numel(sizes));
slowRetention = zeros(height(index),2);
for j=1:height(index)
    raw = readtable(fullfile(data,index.("数据路径")(j)),'Encoding','UTF-8','TextType','string');
    assert(all(raw.origin=="board") && all(diff(raw.seq)==1) && all(diff(raw.ms)==10));
    marked = raw.seq>=index.("标记起点_seq_含")(j) & raw.seq<index.("标记终点_seq_不含")(j);
    assert(sum(marked)==index.("标记样本数")(j));
    x = raw.gz_dps;
    assert(all(isfinite(x)));
    for k=1:numel(cutoff)
        pole = exp(-2*pi*cutoff(k)/fs);
        % Initialize so that the first output equals the first input, as on the board.
        y = filter(1-pole,[1,-pole],x,pole*x(1));
        % Whole-trial low-frequency amplitude, distinct from the hand-marked fast window.
        [slowPsd,slowFreq] = welch_pair([x,y],fs,400);
        slow = slowFreq>=.25 & slowFreq<=1;
        slowRetention(j,k) = sqrt(sum(slowPsd(slow,2))/sum(slowPsd(slow,1)));
        for w=1:numel(sizes)
            [psd,f] = welch_pair([x(marked),y(marked)],fs,sizes(w));
            inside = f>=2 & f<=8;
            h = freqz(1-pole,[1,-pole],f,fs);
            df = f(2)-f(1);
            pIn = df*sum(psd(inside,1));
            pOut = df*sum(psd(inside,2));
            pPred = df*sum(abs(h(inside)).^2.*psd(inside,1));
            direct = 10*log10(pIn/pOut); predicted = 10*log10(pIn/pPred);
            windowError(j,k,w) = predicted-direct;
            if sizes(w)==128
                n = 2*j-2+k;
                ids(n) = index.("试次ID")(j);
                rows(n,:) = [cutoff(k),sum(marked),std(x(marked),1),std(y(marked),1), ...
                             direct,predicted,pIn,pOut];
            end
        end
    end
end
checks = addvars(array2table(rows,'VariableNames',{'cutoff_Hz','n','input_rms_dps', ...
    'output_rms_dps','direct_dB','predicted_dB','input_power','output_power'}), ...
    ids,'Before',1,'NewVariableNames','trial');
checks.prediction_error_dB = checks.predicted_dB - checks.direct_dB;
reference = readtable(fullfile(out,'九次运镜.csv'),'Encoding','UTF-8', ...
    'VariableNamingRule','preserve','TextType','string');
assert(numel(unique(reference.("试次")))==9 && height(reference)==9);
[found,ix] = ismember(checks.trial,reference.("试次")); assert(all(found));
baseline = reference.("标准衰减dB")(ix);
strong = checks.cutoff_Hz==0.65;
baseline(strong) = reference.("加强衰减dB")(ix(strong));
checks.python_diff_dB = checks.direct_dB - baseline;
assert(max(abs(checks.python_diff_dB))<1e-8,'Independent replay disagrees with the report.');
writetable(checks,fullfile(out,'MATLAB_逐次频带核对.csv'),'Encoding','UTF-8');
errors = squeeze(median(abs(windowError),1))';
winTable = table(sizes',errors(:,1),errors(:,2),'VariableNames', ...
    {'window_samples','median_absolute_error_standard_dB','median_absolute_error_strong_dB'});
writetable(winTable,fullfile(out,'MATLAB_窗长对照.csv'));
slowTable = table(index.("试次ID"),100*slowRetention(:,1),100*slowRetention(:,2), ...
    'VariableNames',{'trial','standard_lowband_amplitude_pct','strong_lowband_amplitude_pct'});
writetable(slowTable,fullfile(out,'MATLAB_整段慢变保留.csv'),'Encoding','UTF-8');

panel = figure('Visible','off','Color','w','Position',[50 50 890 335]);
layout = tiledlayout(panel,1,2,'TileSpacing','compact','Padding','compact');
colors = [0 .41 .44; .67 .26 .10]; labels = ["1.5 Hz","0.65 Hz"];
for m=1:2
    ax = nexttile(layout); hold(ax,'on');
    lines = gobjects(2,1);
    for k=1:2
        if m==1
            curve=100*abs(theory(:,k)); dots=100*gain(:,k);
        else
            curve=-angle(theory(:,k))./(2*pi*freq)*1000; dots=lag(:,k);
        end
        lines(k)=semilogx(ax,freq,curve,'Color',colors(k,:),'LineWidth',1.7);
        semilogx(ax,tones,dots,'o','Color',colors(k,:),'MarkerFaceColor','w','LineWidth',1.25);
    end
    set(ax,'XScale','log','XLim',[.15 12],'XTick',[.2 .5 1 2 4 8], ...
        'FontName','Microsoft YaHei','FontSize',11,'Box','off');
    xlabel(ax,'频率（Hz）'); grid(ax,'on');ax.GridAlpha=.16;
    if m==1, ylabel(ax,'幅值保留（%）'); ylim(ax,[0 105]);
    else, ylabel(ax,'相位延迟（ms）'); end
    legend(ax,lines,labels,'Location','northeast','Box','off');
end
exportgraphics(panel,fullfile(figures,'06-matlab-response.pdf'),'ContentType','vector');
close(panel);
movie = fullfile(root,'03_code','可视化','手势实验台','防抖素材','pixel4-run-full.mp4');
if isfile(movie)
vid = VideoReader(movie);
triplet = read(vid,253);   % Three equal panels in one encoded frame, source time ~14.4 s.
assert(size(triplet,2)==1536 && size(triplet,1)==288);
imwrite(triplet(:,1:512,:), fullfile(figures,'pixel_raw.jpg'),'Quality',94);
imwrite(triplet(:,1025:1536,:),fullfile(figures,'pixel_strong.jpg'),'Quality',94);
else
    fprintf('Pixel 4 clip not generated; skipping optional still frames.\n');
end
disp(toneTable);
disp(winTable);
fprintf('Whole-trial 0.25-1 Hz amplitude retention: %.3f%%, %.3f%% (medians)\n', ...
    100*median(slowRetention(:,1)),100*median(slowRetention(:,2)));
for fc=cutoff
    s=checks(checks.cutoff_Hz==fc,:);
    fprintf('fc=%.2f direct_med=%.6f predicted_med=%.6f median_abs=%.6f max_abs=%.6f\n', ...
        fc,median(s.direct_dB),median(s.predicted_dB),median(abs(s.prediction_error_dB)),max(abs(s.prediction_error_dB)));
end
fprintf('Max Python difference %.3g dB. MATLAB %s\n',max(abs(checks.python_diff_dB)),version);
end

function [s,f] = welch_pair(x,fs,lengthWindow)
% Same segment-wise demeaning and periodic Hann window as scipy.signal.welch.
win = hann(lengthWindow,'periodic');
starts = 1:lengthWindow/2:size(x,1)-lengthWindow+1;
assert(~isempty(starts),'Marked interval is shorter than one Welch window.');
nfft = max(256,lengthWindow);
s = zeros(nfft/2+1, size(x,2));
for first=starts
    frame = x(first:first+lengthWindow-1,:);
    [one,f] = pwelch(frame-mean(frame,1),win,0,nfft,fs,'onesided');
    s = s+one;
end
s = s/numel(starts);
end
