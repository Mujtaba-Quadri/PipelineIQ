package iq;

import java.nio.file.*;
import java.time.*;
import java.util.*;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.concurrent.ConcurrentHashMap;
import jakarta.servlet.http.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.client.*;
import org.springframework.web.server.ResponseStatusException;
import org.springframework.http.*;
import org.springframework.core.io.FileSystemResource;

@SpringBootApplication
@RestController
@RequestMapping("/api")
public class Pipeline {
    public static void main(String[] args) { SpringApplication.run(Pipeline.class, args); }
    private final JdbcTemplate db;
    private final RestClient engine;
    private final Map<String,Long> locks = new ConcurrentHashMap<>();
    public Pipeline(JdbcTemplate db) {
        this.db=db;
        engine=RestClient.builder().requestFactory(new org.springframework.http.client.JdkClientHttpRequestFactory(
            java.net.http.HttpClient.newBuilder().version(java.net.http.HttpClient.Version.HTTP_1_1).build())).baseUrl("http://127.0.0.1:8112")
            .defaultHeader("X-Engine",System.getenv("ENGINE_KEY")).build();
    }
    static boolean matches(String value, String name){
        return value!=null && MessageDigest.isEqual(value.getBytes(StandardCharsets.UTF_8),
            System.getenv(name).getBytes(StandardCharsets.UTF_8));
    }
    static void auth(HttpServletRequest r) {
        var s=r.getSession(false);
        if (s==null || !Boolean.TRUE.equals(s.getAttribute("owner")))
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED,"Sign in again");
        if (!r.getMethod().equals("GET") && !"1".equals(r.getHeader("X-Pipeline")))
            throw new ResponseStatusException(HttpStatus.FORBIDDEN,"Missing request header");
    }
    @PostMapping("/login")
    synchronized Map<String,Boolean> login(HttpServletRequest r,@RequestBody Map<String,String> body){
        if(!"1".equals(r.getHeader("X-Pipeline"))) throw new ResponseStatusException(HttpStatus.FORBIDDEN);
        long now=System.currentTimeMillis();
        if (locks.getOrDefault("until",0L)>now) throw new ResponseStatusException(HttpStatus.TOO_MANY_REQUESTS,"Wait 30 seconds");
        if(!matches(body.get("key"),"OWNER_KEY")){
            if(locks.merge("count",1L,Long::sum)>=8){locks.clear();locks.put("until",now+30000);}
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED,"Incorrect owner key");
        }
        locks.clear();
        if(r.getSession(false)!=null) r.getSession(false).invalidate();
        r.getSession(true).setAttribute("owner",true);
        return Map.of("ok",true);
    }
    @PostMapping("/logout")
    void logout(HttpServletRequest r){auth(r);r.getSession().invalidate();}

    @GetMapping("/workspace")
    Map<String,Object> workspace(HttpServletRequest r){
        auth(r);
        return Map.of("sql",db.queryForObject("select definition from workspace where id=1",String.class),
                      "jobs",db.queryForList("""
        select j.name, j.interval_s, e.status, e.duration_ms, e.note, e.flagged,
          coalesce(e.received,j.created) as last_seen,
          (now()>coalesce(e.received,j.created)+j.interval_s*interval '1 second') as late,
          (select count(*) from events where job=j.name) as runs
        from jobs j left join lateral
          (select * from events where job=j.name order by id desc limit 1) e on true
        order by j.name
        """));
    }
    @PostMapping("/definition")
    void save(HttpServletRequest r,@RequestBody Map<String,String> body){
        auth(r);
        forward("/api/analyze",body);
        db.update("update workspace set definition=? where id=1",body.get("sql"));
    }
    @PostMapping("/analyze")
    Map analyze(HttpServletRequest r,@RequestBody Map<String,String> body){
        auth(r);return forward("/api/analyze",body);
    }
    Map forward(String path,Object body){
        try{return engine.post().uri(path).body(body).retrieve().body(Map.class);}
        catch(HttpClientErrorException e){
            var msg=e.getResponseBodyAsString();
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST,msg);
        }catch(RestClientException e){
            throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE,"Analysis service unavailable");
        }
    }
    record Job(@NotBlank @Size(max=200) String name,@Min(5) @Max(31536000) int seconds){}
    @PostMapping("/jobs")
    void register(HttpServletRequest r,@Valid @RequestBody Job j){
        auth(r);
        db.update("insert into jobs(name,interval_s) values(?,?) on conflict(name) do update set interval_s=excluded.interval_s",j.name().trim(),j.seconds());
    }
    @GetMapping("/history")
    List<Map<String,Object>> history(HttpServletRequest r,@RequestParam String job){
        auth(r);
        return db.queryForList("select id,status,duration_ms,note,received,flagged,score from events where job=? order by id desc",job);
    }
    record Event(@NotBlank @Size(max=200) String job,@NotBlank @Size(max=150) String eventId,
                 @NotNull @Pattern(regexp="success|failure|running") String status,
                 @NotNull @Min(0) Long durationMs,@Size(max=500) String note){}
    @Transactional
    @PostMapping("/events")
    Map<String,Object> recordEvent(HttpServletRequest r,@Valid @RequestBody Event e){
        var bearer=r.getHeader("Authorization");
        if(bearer==null || !bearer.startsWith("Bearer ") || !matches(bearer.substring(7),"INGEST_KEY")) auth(r);
        if(db.queryForList("select name from jobs where name=? for update",e.job()).isEmpty())
            throw new ResponseStatusException(HttpStatus.NOT_FOUND,"Register this source first");
        var existing=db.queryForList("select status,duration_ms,note from events where job=? and event_key=?",e.job(),e.eventId());
        if(!existing.isEmpty()){
            var old=existing.get(0);
            if(!e.status().equals(old.get("status")) || !e.durationMs().equals(old.get("duration_ms")) || !Objects.equals(e.note(),old.get("note")))
                throw new ResponseStatusException(HttpStatus.CONFLICT,"Event ID reused with different values");
            return Map.of("duplicate",true);
        }
        Map<?,?> result=Map.of("flagged",false);
        if(e.status().equals("success")){
            var times=db.queryForList("select duration_ms from events where job=? and status='success' order by id",Long.class,e.job());
            if(times.size()>=10) result=forward("/score",Map.of("history",times,"value",e.durationMs()));
        }
        db.update("insert into events(job,event_key,status,duration_ms,note,flagged,score) values(?,?,?,?,?,?,?)",
            e.job(),e.eventId(),e.status(),e.durationMs(),e.note(),result.get("flagged"),result.get("score"));
        return Map.of("duplicate",false,"analysis",result);
    }
    @GetMapping("/traces")
    ResponseEntity<FileSystemResource> traces(HttpServletRequest r,@RequestParam(defaultValue="false") boolean csv){
        auth(r);
        var file=new FileSystemResource(csv?".local/scores.csv":".local/summary.json");
        if(!file.exists())throw new ResponseStatusException(HttpStatus.NOT_FOUND,"Run fetch_traces.py and runtime_model.py first");
        var builder=ResponseEntity.ok().contentType(MediaType.parseMediaType(csv?"text/csv":"application/json"));
        if(csv)builder.header("Content-Disposition","attachment; filename=runtime-scores.csv");
        return builder.body(file);
    }
}
